"""
Storage and deduplication functionality for job listings.
"""
import os
import sqlite3
import json
from typing import List, Set
from pathlib import Path


class JobStorage:
    """Handles storage and deduplication of job listings."""
    
    def __init__(self, db_path: str = "job_listings.db"):
        """Initialize the storage with SQLite database."""
        self.db_path = db_path
        self._init_database()
    
    def _init_database(self):
        """Initialize the SQLite database with required tables."""
        with sqlite3.connect(self.db_path) as conn:
            # Create table with all job fields
            conn.execute("""
                CREATE TABLE IF NOT EXISTS processed_jobs (
                    listing_id TEXT PRIMARY KEY,
                    date_processed TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    employer TEXT,
                    job_title TEXT,
                    job_description TEXT,
                    pay TEXT,
                    location TEXT,
                    benefits TEXT,
                    training_required TEXT,
                    training_provided TEXT,
                    company_homepage TEXT,
                    url TEXT,
                    date_posted TEXT,
                    scrape_uid TEXT
                )
            """)
            
            # Add new columns to existing table if they don't exist (for backward compatibility)
            try:
                conn.execute("ALTER TABLE processed_jobs ADD COLUMN job_description TEXT")
            except sqlite3.OperationalError:
                pass  # Column already exists
            
            try:
                conn.execute("ALTER TABLE processed_jobs ADD COLUMN pay TEXT")
            except sqlite3.OperationalError:
                pass
                
            try:
                conn.execute("ALTER TABLE processed_jobs ADD COLUMN benefits TEXT")
            except sqlite3.OperationalError:
                pass
                
            try:
                conn.execute("ALTER TABLE processed_jobs ADD COLUMN training_required TEXT")
            except sqlite3.OperationalError:
                pass
                
            try:
                conn.execute("ALTER TABLE processed_jobs ADD COLUMN training_provided TEXT")
            except sqlite3.OperationalError:
                pass
                
            try:
                conn.execute("ALTER TABLE processed_jobs ADD COLUMN company_homepage TEXT")
            except sqlite3.OperationalError:
                pass
                
            try:
                conn.execute("ALTER TABLE processed_jobs ADD COLUMN url TEXT")
            except sqlite3.OperationalError:
                pass
                
            try:
                conn.execute("ALTER TABLE processed_jobs ADD COLUMN date_posted TEXT")
            except sqlite3.OperationalError:
                pass
                
            try:
                conn.execute("ALTER TABLE processed_jobs ADD COLUMN scrape_uid TEXT")
            except sqlite3.OperationalError:
                pass
            
            conn.commit()
    
    def get_seen_ids(self) -> Set[str]:
        """
        Get set of previously processed job listing IDs.
        
        Returns:
            Set of listing IDs that have been processed before
        """
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.execute("SELECT listing_id FROM processed_jobs")
            return {row[0] for row in cursor.fetchall()}
    
    def save_new_jobs(self, jobs: List[dict]):
        """
        Save new job listings to the database.
        
        Args:
            jobs: List of job dictionaries with listing_id field
        """
        if not jobs:
            return
        
        with sqlite3.connect(self.db_path) as conn:
            for job in jobs:
                try:
                    conn.execute("""
                        INSERT OR REPLACE INTO processed_jobs 
                        (listing_id, employer, job_title, job_description, pay, location,
                         benefits, training_required, training_provided, company_homepage,
                         url, date_posted, scrape_uid)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """, (
                        job.get('listing_id', ''),
                        job.get('employer', ''),
                        job.get('job_title', ''),
                        job.get('job_description', ''),
                        job.get('pay', ''),
                        job.get('location', ''),
                        job.get('benefits', 'NA'),
                        job.get('training_required', 'NA'),
                        job.get('training_provided', 'NA'),
                        job.get('company_homepage', ''),
                        job.get('url', ''),
                        job.get('date_posted', ''),
                        job.get('scrape_uid', '')
                    ))
                except Exception as e:
                    print(f"Error saving job {job.get('listing_id', 'unknown')}: {e}")
            
            conn.commit()
    
    def get_stats(self) -> dict:
        """
        Get statistics about processed jobs.
        
        Returns:
            Dictionary with processing statistics
        """
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.execute("SELECT COUNT(*) FROM processed_jobs")
            total_processed = cursor.fetchone()[0]
            
            cursor = conn.execute("""
                SELECT COUNT(*) FROM processed_jobs 
                WHERE date_processed >= datetime('now', '-7 days')
            """)
            processed_last_week = cursor.fetchone()[0]
            
            cursor = conn.execute("""
                SELECT employer, COUNT(*) as count 
                FROM processed_jobs 
                GROUP BY employer 
                ORDER BY count DESC 
                LIMIT 5
            """)
            top_employers = cursor.fetchall()
            
            return {
                'total_processed': total_processed,
                'processed_last_week': processed_last_week,
                'top_employers': top_employers
            }
    
    def cleanup_old_records(self, days_to_keep: int = 90):
        """
        Remove old records to keep database size manageable.
        
        Args:
            days_to_keep: Number of days of records to keep
        """
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.execute("""
                DELETE FROM processed_jobs 
                WHERE date_processed < datetime('now', '-{} days')
            """.format(days_to_keep))
            
            deleted_count = cursor.rowcount
            conn.commit()
            
            if deleted_count > 0:
                print(f"Cleaned up {deleted_count} old records")


class JSONLStorage:
    """Alternative storage using JSONL file format."""
    
    def __init__(self, file_path: str = "processed_jobs.jsonl"):
        """Initialize JSONL storage."""
        self.file_path = Path(file_path)
    
    def get_seen_ids(self) -> Set[str]:
        """Get set of previously processed job listing IDs from JSONL file."""
        seen_ids = set()
        
        if not self.file_path.exists():
            return seen_ids
        
        try:
            with open(self.file_path, 'r', encoding='utf-8') as f:
                for line in f:
                    if line.strip():
                        try:
                            job = json.loads(line)
                            listing_id = job.get('listing_id')
                            if listing_id:
                                seen_ids.add(listing_id)
                        except json.JSONDecodeError:
                            continue
        except Exception as e:
            print(f"Error reading JSONL file: {e}")
        
        return seen_ids
    
    def save_new_jobs(self, jobs: List[dict]):
        """Save new jobs to JSONL file."""
        if not jobs:
            return
        
        try:
            with open(self.file_path, 'a', encoding='utf-8') as f:
                for job in jobs:
                    # Add timestamp
                    from datetime import datetime
                    job['date_processed'] = datetime.now().isoformat()
                    f.write(json.dumps(job) + '\n')
        except Exception as e:
            print(f"Error saving to JSONL file: {e}")


# Convenience functions for backward compatibility
def load_seen_ids(storage_type: str = "sqlite") -> Set[str]:
    """
    Load previously seen job listing IDs.
    
    Args:
        storage_type: Either "sqlite" or "jsonl"
        
    Returns:
        Set of previously processed listing IDs
    """
    if storage_type == "jsonl":
        storage = JSONLStorage()
    else:
        storage = JobStorage()
    
    return storage.get_seen_ids()


def save_new_ids(jobs: List[dict], storage_type: str = "sqlite"):
    """
    Save new job listings.
    
    Args:
        jobs: List of job dictionaries or list of IDs (for backward compatibility)
        storage_type: Either "sqlite" or "jsonl"
    """
    # Handle backward compatibility - if jobs is a list of strings (IDs)
    if jobs and isinstance(jobs[0], str):
        jobs = [{'listing_id': job_id} for job_id in jobs]
    
    if storage_type == "jsonl":
        storage = JSONLStorage()
    else:
        storage = JobStorage()
    
    storage.save_new_jobs(jobs)
