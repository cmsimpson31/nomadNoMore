#!/usr/bin/env python3
"""
Database cleanup script to remove invalid records.
"""
import sqlite3
import re


def cleanup_invalid_scrape_uids(db_path: str = "job_listings.db"):
    """
    Remove database records that don't have valid scrape_uid values.
    
    Args:
        db_path: Path to the SQLite database
    """
    print("🧹 Cleaning up invalid database records...")
    print("=" * 50)
    
    try:
        with sqlite3.connect(db_path) as conn:
            # First, let's see what we're dealing with
            cursor = conn.execute("SELECT COUNT(*) FROM processed_jobs")
            total_records = cursor.fetchone()[0]
            print(f"Total records in database: {total_records}")
            
            # Find records with missing or invalid scrape_uid
            cursor = conn.execute("""
                SELECT listing_id, employer, job_title, scrape_uid 
                FROM processed_jobs 
                WHERE scrape_uid IS NULL 
                   OR scrape_uid = '' 
                   OR scrape_uid GLOB '[0-9]*'
                ORDER BY date_processed DESC
            """)
            invalid_records = cursor.fetchall()
            
            print(f"Found {len(invalid_records)} records with invalid scrape_uid:")
            
            if invalid_records:
                print("\nInvalid records (first 10):")
                for i, record in enumerate(invalid_records[:10]):
                    listing_id, employer, job_title, scrape_uid = record
                    scrape_uid_display = scrape_uid if scrape_uid else "(empty)"
                    print(f"  {i+1}. {listing_id}: {employer} - {job_title[:40]}... | scrape_uid: {scrape_uid_display}")
                
                if len(invalid_records) > 10:
                    print(f"  ... and {len(invalid_records) - 10} more")
                
                print()
                response = input("Delete these invalid records? (y/N): ")
                
                if response.lower() in ['y', 'yes']:
                    # Delete invalid records
                    cursor = conn.execute("""
                        DELETE FROM processed_jobs 
                        WHERE scrape_uid IS NULL 
                           OR scrape_uid = '' 
                           OR scrape_uid GLOB '[0-9]*'
                    """)
                    
                    deleted_count = cursor.rowcount
                    conn.commit()
                    
                    print(f"✅ Deleted {deleted_count} invalid records")
                    
                    # Show final count
                    cursor = conn.execute("SELECT COUNT(*) FROM processed_jobs")
                    remaining_records = cursor.fetchone()[0]
                    print(f"Remaining valid records: {remaining_records}")
                    
                else:
                    print("❌ Cleanup cancelled - no records deleted")
            else:
                print("✅ No invalid records found - database is clean!")
                
    except Exception as e:
        print(f"❌ Error during cleanup: {e}")


def show_scrape_uid_stats(db_path: str = "job_listings.db"):
    """Show statistics about scrape_uid values in the database."""
    print("📊 Scrape UID Statistics")
    print("=" * 30)
    
    try:
        with sqlite3.connect(db_path) as conn:
            # Total records
            cursor = conn.execute("SELECT COUNT(*) FROM processed_jobs")
            total = cursor.fetchone()[0]
            print(f"Total records: {total}")
            
            # Records with valid scrape_uid (8-character alphanumeric)
            cursor = conn.execute("""
                SELECT COUNT(*) FROM processed_jobs 
                WHERE scrape_uid IS NOT NULL 
                  AND scrape_uid != '' 
                  AND LENGTH(scrape_uid) = 8
                  AND scrape_uid NOT GLOB '[0-9]*'
            """)
            valid_uid = cursor.fetchone()[0]
            print(f"Valid scrape_uid: {valid_uid}")
            
            # Records with empty scrape_uid
            cursor = conn.execute("""
                SELECT COUNT(*) FROM processed_jobs 
                WHERE scrape_uid IS NULL OR scrape_uid = ''
            """)
            empty_uid = cursor.fetchone()[0]
            print(f"Empty scrape_uid: {empty_uid}")
            
            # Records with all-digit scrape_uid (likely corrupted)
            cursor = conn.execute("""
                SELECT COUNT(*) FROM processed_jobs 
                WHERE scrape_uid GLOB '[0-9]*' AND scrape_uid != ''
            """)
            digit_uid = cursor.fetchone()[0]
            print(f"All-digit scrape_uid (corrupted): {digit_uid}")
            
            print(f"\nData quality: {valid_uid}/{total} records have valid scrape_uid ({valid_uid/total*100:.1f}%)")
            
    except Exception as e:
        print(f"❌ Error reading database: {e}")


if __name__ == "__main__":
    import argparse
    
    parser = argparse.ArgumentParser(description='Clean up invalid database records')
    parser.add_argument('--stats-only', action='store_true',
                       help='Only show statistics, do not clean')
    parser.add_argument('--db-path', default='job_listings.db',
                       help='Path to database file (default: job_listings.db)')
    
    args = parser.parse_args()
    
    if args.stats_only:
        show_scrape_uid_stats(args.db_path)
    else:
        show_scrape_uid_stats(args.db_path)
        print()
        cleanup_invalid_scrape_uids(args.db_path)
