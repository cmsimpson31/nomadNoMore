"""
Main entry point for Adzuna Job Intelligence system.
"""
import os
import sys
import argparse
import time
import sqlite3
from pathlib import Path
from dotenv import load_dotenv
import pandas as pd

# Add src directory to path for imports
sys.path.append(str(Path(__file__).parent))

from adzuna_client import fetch_jobs
from llm_enricher import enrich_fields
from storage import JobStorage, load_seen_ids, save_new_ids


def main():
    """Main execution function."""
    # Environment variables already loaded at startup
    
    # Parse command line arguments
    parser = argparse.ArgumentParser(description='Fetch and enrich job listings from Adzuna API')
    parser.add_argument('--location', default='Portland, Oregon', 
                       help='Location to search for jobs (default: Portland, Oregon)')
    parser.add_argument('--distance', type=int, default=25,
                       help='Search radius in miles (default: 25)')
    parser.add_argument('--count', type=int, default=100,
                       help='Number of job listings to fetch (default: 100)')
    parser.add_argument('--output', default='adzuna_results.csv',
                       help='Output file name (default: adzuna_results.csv)')
    parser.add_argument('--exclude', type=str, nargs='*', default=[],
                       help='Keywords to exclude from job titles (e.g., --exclude nurse travel medical)')
    parser.add_argument('--stats', action='store_true',
                       help='Show processing statistics and exit')
    parser.add_argument('--sync', action='store_true',
                       help='Sync database to CSV (recover interrupted processing)')
    
    args = parser.parse_args()
    
    # Initialize storage
    storage = JobStorage()
    
    # Show stats if requested
    if args.stats:
        show_stats(storage)
        return
    
    # Handle sync mode
    if args.sync:
        sync_database_to_csv(args, storage)
        return
    
    # Handle reprocessing mode when count is 0
    if args.count == 0:
        reprocess_existing_data(args, storage)
        return
    
    print("Fetching jobs from Adzuna API...")
    print(f"   Location: {args.location}")
    print(f"   Distance: {args.distance} miles")
    print(f"   Count: {args.count}")
    print()
    
    try:
        # Load previously seen job IDs first
        seen_ids = load_seen_ids('sqlite')  # Always use sqlite storage
        print(f"INFO: Found {len(seen_ids)} previously processed jobs")
        
        # Fetch jobs from Adzuna API with full processing (URL resolution, scraping, etc.)
        new_jobs = fetch_jobs(args.location, args.distance, args.count, resolve_urls=True, seen_ids=seen_ids, scrape_descriptions=True, exclude_keywords=args.exclude)
        
        if not new_jobs:
            print("INFO: No new jobs found. All available jobs have been processed already.")
            return
        
        print(f"SUCCESS: Found {len(new_jobs)} new unique jobs")
        
        # Note: URL resolution, scraping, and LLM enrichment already happened per-job in fetch_jobs()
        # This ensures maximum data safety and real-time processing
        
        # Convert to DataFrame for final output
        df = pd.DataFrame(new_jobs)
        
        # Note: Jobs are already saved to database per-job during processing
        print(f"INFO: All {len(new_jobs)} jobs already saved to database during processing")
        
        # Prepare final output (remove raw_data for cleaner output)
        output_df = df.drop(columns=['raw_data'], errors='ignore')
        
        # Ensure columns are in the correct order
        correct_column_order = [
            'employer', 'job_title', 'job_description', 'pay', 'location',
            'benefits', 'training_required', 'training_provided', 'company_homepage',
            'listing_id', 'url', 'date_posted', 'scrape_uid'
        ]
        
        # Reorder columns to match (only include columns that exist)
        available_columns = [col for col in correct_column_order if col in output_df.columns]
        output_df = output_df[available_columns]
        
        # Always save as CSV with proper encoding
        # Check if file exists to determine if we need headers
        file_exists = os.path.exists(args.output)
        
        if file_exists:
            # Append to existing file without headers
            output_df.to_csv(args.output, mode='a', header=False, index=False, 
                            encoding='utf-8-sig', quoting=1)  # QUOTE_ALL for safety
            print(f"SUCCESS: Appended {len(new_jobs)} new jobs to existing file: {args.output}")
        else:
            # Create new file with headers
            output_df.to_csv(args.output, index=False, encoding='utf-8-sig', quoting=1)  # QUOTE_ALL for safety
            print(f"SUCCESS: Created new file with {len(new_jobs)} jobs: {args.output}")
        print(f"SUMMARY: Total unique jobs processed: {len(new_jobs)}")
        
        # Show sample of results
        print("\nSample of processed jobs:")
        sample_cols = ['employer', 'job_title', 'pay', 'benefits']
        print(output_df[sample_cols].head(3).to_string(index=False))
        
    except Exception as e:
        print(f"ERROR: {e}")
        sys.exit(1)


def reprocess_existing_data(args, storage: JobStorage):
    """Reprocess existing CSV data to enrich with URLs and LLM data."""
    print("REPROCESSING MODE: Enriching existing data...")
    print("=" * 50)
    
    # Check if output file exists
    if not os.path.exists(args.output):
        print(f"ERROR: Output file '{args.output}' not found.")
        print("Nothing to reprocess. Run with --count > 0 to fetch new jobs first.")
        return
    
    print(f"Loading existing data from: {args.output}")
    
    try:
        # Load existing CSV data
        df = pd.read_csv(args.output)
        print(f"Found {len(df)} existing jobs to reprocess")
        
        if len(df) == 0:
            print("No jobs found in the CSV file.")
            return
        
        # Convert DataFrame to job dictionaries for processing
        jobs = df.to_dict('records')
        
        # Always do full processing: URL resolution + scraping
        print("\nResolving URLs and scraping descriptions for existing jobs...")
        # Import here to avoid circular imports
        from adzuna_client import AdzunaClient
        client = AdzunaClient("", "")  # Empty credentials since we're not calling API
        jobs = client._resolve_job_urls(jobs, scrape_descriptions=True)
        
        # Convert back to DataFrame
        df = pd.DataFrame(jobs)
        
        # Always do LLM enrichment
        print("\nEnriching jobs with LLM inference...")
        df = enrich_fields(df)
        print("SUCCESS: LLM enrichment completed")
        
        # Remove raw_data column if it exists (from URL resolution)
        df = df.drop(columns=['raw_data'], errors='ignore')
        
        # Save the enriched data back to the same file
        df.to_csv(args.output, index=False, encoding='utf-8-sig', quoting=1)  # QUOTE_ALL for safety
        print(f"\nSUCCESS: Reprocessed and updated {len(df)} jobs in {args.output}")
        
        # Show sample of results
        print("\nSample of reprocessed jobs:")
        sample_cols = ['employer', 'job_title', 'pay', 'benefits']
        available_cols = [col for col in sample_cols if col in df.columns]
        if available_cols:
            print(df[available_cols].head(3).to_string(index=False))
        
    except Exception as e:
        print(f"ERROR: Failed to reprocess data: {e}")
        sys.exit(1)


def sync_database_to_csv(args, storage: JobStorage):
    """Sync database entries to CSV file (recover from interrupted processing)."""
    print("SYNC MODE: Recovering data from database to CSV...")
    print("=" * 50)
    
    try:
        # Get all jobs from database with complete data
        with sqlite3.connect(storage.db_path) as conn:
            cursor = conn.execute("""
                SELECT listing_id, employer, job_title, job_description, pay, location,
                       benefits, training_required, training_provided, company_homepage,
                       url, date_posted, scrape_uid, date_processed
                FROM processed_jobs 
                ORDER BY date_processed DESC
            """)
            db_jobs = cursor.fetchall()
        
        if not db_jobs:
            print("No jobs found in database.")
            return
        
        print(f"Found {len(db_jobs)} jobs in database")
        
        # Check what's already in CSV
        csv_jobs = set()
        if os.path.exists(args.output):
            try:
                existing_df = pd.read_csv(args.output)
                csv_jobs = set(existing_df['listing_id'].astype(str))
                print(f"Found {len(csv_jobs)} jobs already in CSV")
            except Exception as e:
                print(f"Error reading existing CSV: {e}")
        
        # Find jobs in database but not in CSV
        missing_jobs = []
        for db_job in db_jobs:
            listing_id = str(db_job[0])
            if listing_id not in csv_jobs:
                # Create job dict with EXACT column order matching CSV header using ALL database data
                missing_jobs.append({
                    'employer': db_job[1] or '',                      # Column 1
                    'job_title': db_job[2] or '',                    # Column 2
                    'job_description': db_job[3] or '',              # Column 3 - actual description from DB
                    'pay': db_job[4] or '',                          # Column 4 - actual pay from DB
                    'location': db_job[5] or '',                     # Column 5
                    'benefits': db_job[6] or 'NA',                   # Column 6 - actual benefits from DB
                    'training_required': db_job[7] or 'NA',          # Column 7 - actual training from DB
                    'training_provided': db_job[8] or 'NA',          # Column 8 - actual training from DB
                    'company_homepage': db_job[9] or '',             # Column 9 - actual homepage from DB
                    'listing_id': listing_id,                        # Column 10
                    'url': db_job[10] or '',                         # Column 11 - actual URL from DB
                    'date_posted': db_job[11] or '',                 # Column 12 - actual date from DB
                    'scrape_uid': db_job[12] or ''                   # Column 13 - actual scrape_uid from DB!
                })
        
        if not missing_jobs:
            print("✅ CSV is already up to date with database!")
            return
        
        print(f"Found {len(missing_jobs)} jobs in database that are missing from CSV")
        
        # Create DataFrame with proper column order
        missing_df = pd.DataFrame(missing_jobs)
        
        # Ensure columns are in the correct order to match existing CSV
        correct_column_order = [
            'employer', 'job_title', 'job_description', 'pay', 'location',
            'benefits', 'training_required', 'training_provided', 'company_homepage',
            'listing_id', 'url', 'date_posted', 'scrape_uid'
        ]
        
        # Reorder columns to match
        missing_df = missing_df[correct_column_order]
        
        # Save to CSV
        file_exists = os.path.exists(args.output)
        if file_exists:
            missing_df.to_csv(args.output, mode='a', header=False, index=False, encoding='utf-8-sig', quoting=1)
            print(f"✅ Appended {len(missing_jobs)} recovered jobs to {args.output}")
        else:
            missing_df.to_csv(args.output, index=False, encoding='utf-8-sig', quoting=1)
            print(f"✅ Created {args.output} with {len(missing_jobs)} recovered jobs")
        
        print(f"SYNC COMPLETE: Recovered {len(missing_jobs)} jobs from interrupted processing")
        
    except Exception as e:
        print(f"ERROR: Failed to sync database to CSV: {e}")


def show_stats(storage: JobStorage):
    """Display processing statistics."""
    stats = storage.get_stats()
    
    print("Job Processing Statistics")
    print("=" * 40)
    print(f"Total jobs processed: {stats['total_processed']:,}")
    print(f"Jobs processed last week: {stats['processed_last_week']:,}")
    print()
    
    if stats['top_employers']:
        print("Top Employers:")
        for employer, count in stats['top_employers']:
            print(f"   {employer}: {count} jobs")
    
    print()


def validate_environment():
    """Validate that required environment variables are set."""
    required_vars = ['ADZUNA_APP_ID', 'ADZUNA_APP_KEY']
    missing_vars = [var for var in required_vars if not os.getenv(var)]
    
    if missing_vars:
        print("ERROR: Missing required environment variables:")
        for var in missing_vars:
            print(f"   {var}")
        print()
        print("Please set these in your .env file or environment.")
        print("See env.example for the required format.")
        sys.exit(1)
    
    # Check OpenAI key if LLM enrichment is enabled
    if not os.getenv('OPENAI_API_KEY'):
        print("WARNING: OPENAI_API_KEY not set. LLM enrichment will be skipped.")
        print("   Set this key to enable automatic field inference.")
        print()


if __name__ == "__main__":
    print("Adzuna Job Intelligence System")
    print("=" * 40)
    
    # Load environment variables first
    load_dotenv(Path(__file__).parent.parent / '.env')
    
    # Validate environment
    validate_environment()
    
    # Run main function
    main()

