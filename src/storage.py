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
            conn.execute("""
                CREATE TABLE IF NOT EXISTS processed_jobs (
                    listing_id TEXT PRIMARY KEY,
                    date_processed TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    employer TEXT,
                    job_title TEXT,
                    location TEXT
                )
            """)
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
                        INSERT OR IGNORE INTO processed_jobs 
                        (listing_id, employer, job_title, location)
                        VALUES (?, ?, ?, ?)
                    """, (
                        job.get('listing_id', ''),
                        job.get('employer', ''),
                        job.get('job_title', ''),
                        job.get('location', '')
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
