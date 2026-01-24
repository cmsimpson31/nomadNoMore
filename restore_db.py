#!/usr/bin/env python3
"""
Restore database from CSV file.
"""
import sqlite3
import pandas as pd
import sys
from pathlib import Path


def restore_db_from_csv(csv_path: str = "adzuna_results.csv", db_path: str = "job_listings.db"):
    """
    Restore database records from CSV file.
    
    Args:
        csv_path: Path to the CSV file
        db_path: Path to the SQLite database
    """
    print("🔄 Restoring database from CSV...")
    print("=" * 50)
    
    if not Path(csv_path).exists():
        print(f"❌ CSV file not found: {csv_path}")
        return
    
    try:
        # Read CSV file
        print(f"Reading CSV file: {csv_path}")
        df = pd.read_csv(csv_path)
        print(f"Found {len(df)} records in CSV")
        
        if len(df) == 0:
            print("❌ CSV file is empty")
            return
        
        # Check what's currently in database
        with sqlite3.connect(db_path) as conn:
            cursor = conn.execute("SELECT COUNT(*) FROM processed_jobs")
            db_count = cursor.fetchone()[0]
            print(f"Current database records: {db_count}")
            
            # Get existing listing IDs from database
            cursor = conn.execute("SELECT listing_id FROM processed_jobs")
            existing_ids = {row[0] for row in cursor.fetchall()}
            print(f"Existing listing IDs in database: {len(existing_ids)}")
        
        # Find CSV records that are missing from database
        csv_records = []
        missing_count = 0
        
        for _, row in df.iterrows():
            listing_id = str(row.get('listing_id', ''))
            if listing_id and listing_id not in existing_ids:
                missing_count += 1
                csv_records.append({
                    'listing_id': listing_id,
                    'employer': row.get('employer', ''),
                    'job_title': row.get('job_title', ''),
                    'job_description': row.get('job_description', ''),
                    'pay': row.get('pay', ''),
                    'location': row.get('location', ''),
                    'benefits': row.get('benefits', 'NA'),
                    'training_required': row.get('training_required', 'NA'),
                    'training_provided': row.get('training_provided', 'NA'),
                    'company_homepage': row.get('company_homepage', ''),
                    'url': row.get('url', ''),
                    'date_posted': row.get('date_posted', ''),
                    'scrape_uid': row.get('scrape_uid', '')
                })
        
        print(f"Found {missing_count} CSV records missing from database")
        
        if missing_count == 0:
            print("✅ Database is already up to date with CSV!")
            return
        
        print(f"\nSample of records to restore (first 5):")
        for i, record in enumerate(csv_records[:5]):
            scrape_uid_display = record['scrape_uid'] if record['scrape_uid'] else "(empty)"
            print(f"  {i+1}. {record['listing_id']}: {record['employer']} - {record['job_title'][:40]}... | scrape_uid: {scrape_uid_display}")
        
        if missing_count > 5:
            print(f"  ... and {missing_count - 5} more")
        
        print()
        response = input(f"Restore {missing_count} records to database? (y/N): ")
        
        if response.lower() in ['y', 'yes']:
            # Insert records into database
            with sqlite3.connect(db_path) as conn:
                success_count = 0
                error_count = 0
                
                for record in csv_records:
                    try:
                        conn.execute("""
                            INSERT OR REPLACE INTO processed_jobs 
                            (listing_id, employer, job_title, job_description, pay, location,
                             benefits, training_required, training_provided, company_homepage,
                             url, date_posted, scrape_uid)
                            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """, (
                            record['listing_id'],
                            record['employer'],
                            record['job_title'],
                            record['job_description'],
                            record['pay'],
                            record['location'],
                            record['benefits'],
                            record['training_required'],
                            record['training_provided'],
                            record['company_homepage'],
                            record['url'],
                            record['date_posted'],
                            record['scrape_uid']
                        ))
                        success_count += 1
                        
                    except Exception as e:
                        print(f"Error restoring record {record['listing_id']}: {e}")
                        error_count += 1
                
                conn.commit()
                
                print(f"✅ Successfully restored {success_count} records to database")
                if error_count > 0:
                    print(f"⚠️  {error_count} records failed to restore")
                
                # Show final database count
                cursor = conn.execute("SELECT COUNT(*) FROM processed_jobs")
                final_count = cursor.fetchone()[0]
                print(f"Final database records: {final_count}")
                
        else:
            print("❌ Restore cancelled")
            
    except Exception as e:
        print(f"❌ Error during restore: {e}")


def show_database_stats(db_path: str = "job_listings.db"):
    """Show detailed database statistics."""
    print("📊 Database Statistics")
    print("=" * 30)
    
    try:
        with sqlite3.connect(db_path) as conn:
            # Total records
            cursor = conn.execute("SELECT COUNT(*) FROM processed_jobs")
            total = cursor.fetchone()[0]
            print(f"Total records: {total}")
            
            # Records with valid scrape_uid (8-character alphanumeric, not all digits)
            cursor = conn.execute("""
                SELECT COUNT(*) FROM processed_jobs 
                WHERE scrape_uid IS NOT NULL 
                  AND scrape_uid != '' 
                  AND LENGTH(scrape_uid) = 8
                  AND scrape_uid NOT GLOB '[0-9]*'
            """)
            valid_uid = cursor.fetchone()[0]
            print(f"Valid scrape_uid (8 chars, mixed): {valid_uid}")
            
            # Records with empty scrape_uid
            cursor = conn.execute("""
                SELECT COUNT(*) FROM processed_jobs 
                WHERE scrape_uid IS NULL OR scrape_uid = ''
            """)
            empty_uid = cursor.fetchone()[0]
            print(f"Empty scrape_uid: {empty_uid}")
            
            # Records with all-digit scrape_uid
            cursor = conn.execute("""
                SELECT COUNT(*) FROM processed_jobs 
                WHERE scrape_uid GLOB '[0-9]*' AND scrape_uid != ''
            """)
            digit_uid = cursor.fetchone()[0]
            print(f"All-digit scrape_uid: {digit_uid}")
            
            # Records with other scrape_uid patterns
            cursor = conn.execute("""
                SELECT COUNT(*) FROM processed_jobs 
                WHERE scrape_uid IS NOT NULL 
                  AND scrape_uid != ''
                  AND LENGTH(scrape_uid) != 8
                  AND scrape_uid NOT GLOB '[0-9]*'
            """)
            other_uid = cursor.fetchone()[0]
            print(f"Other scrape_uid patterns: {other_uid}")
            
            if total > 0:
                print(f"\nData quality: {valid_uid}/{total} records have valid scrape_uid ({valid_uid/total*100:.1f}%)")
            
    except Exception as e:
        print(f"❌ Error reading database: {e}")


if __name__ == "__main__":
    import argparse
    
    parser = argparse.ArgumentParser(description='Restore database from CSV file')
    parser.add_argument('--csv-path', default='adzuna_results.csv',
                       help='Path to CSV file (default: adzuna_results.csv)')
    parser.add_argument('--db-path', default='job_listings.db',
                       help='Path to database file (default: job_listings.db)')
    parser.add_argument('--stats-only', action='store_true',
                       help='Only show statistics, do not restore')
    
    args = parser.parse_args()
    
    if args.stats_only:
        show_database_stats(args.db_path)
    else:
        show_database_stats(args.db_path)
        print()
        restore_db_from_csv(args.csv_path, args.db_path)
