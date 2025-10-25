"""
Main entry point for Adzuna Job Intelligence system.
"""
import os
import sys
import argparse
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
    # Load environment variables
    load_dotenv()
    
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
    parser.add_argument('--format', choices=['csv', 'json'], default='csv',
                       help='Output format (default: csv)')
    parser.add_argument('--no-llm', action='store_true',
                       help='Skip LLM enrichment (faster but less complete data)')
    parser.add_argument('--storage', choices=['sqlite', 'jsonl'], default='sqlite',
                       help='Storage backend for deduplication (default: sqlite)')
    parser.add_argument('--stats', action='store_true',
                       help='Show processing statistics and exit')
    
    args = parser.parse_args()
    
    # Initialize storage
    storage = JobStorage()
    
    # Show stats if requested
    if args.stats:
        show_stats(storage)
        return
    
    print(f"🔍 Fetching jobs from Adzuna API...")
    print(f"   Location: {args.location}")
    print(f"   Distance: {args.distance} miles")
    print(f"   Count: {args.count}")
    print()
    
    try:
        # Fetch jobs from Adzuna API
        jobs = fetch_jobs(args.location, args.distance, args.count)
        print(f"✅ Fetched {len(jobs)} jobs from Adzuna API")
        
        if not jobs:
            print("❌ No jobs found. Check your search parameters.")
            return
        
        # Load previously seen job IDs
        seen_ids = load_seen_ids(args.storage)
        print(f"📋 Found {len(seen_ids)} previously processed jobs")
        
        # Filter out duplicate jobs
        new_jobs = [job for job in jobs if job['listing_id'] not in seen_ids]
        print(f"🆕 Found {len(new_jobs)} new jobs (filtered {len(jobs) - len(new_jobs)} duplicates)")
        
        if not new_jobs:
            print("✨ No new jobs to process!")
            return
        
        # Convert to DataFrame for easier processing
        df = pd.DataFrame(new_jobs)
        
        # Enrich with LLM if enabled
        if not args.no_llm:
            print(f"🤖 Enriching jobs with LLM inference...")
            df = enrich_fields(df)
            print("✅ LLM enrichment completed")
        else:
            # Fill missing fields with NA
            df['benefits'] = 'NA'
            df['training_required'] = 'NA'
            df['training_provided'] = 'NA'
            print("⏭️  Skipped LLM enrichment")
        
        # Save processed job IDs to prevent duplicates
        save_new_ids(new_jobs, args.storage)
        print(f"💾 Saved {len(new_jobs)} job IDs to storage")
        
        # Prepare final output (remove raw_data for cleaner output)
        output_df = df.drop(columns=['raw_data'], errors='ignore')
        
        # Save results
        if args.format == 'json':
            output_file = args.output.replace('.csv', '.json')
            output_df.to_json(output_file, orient='records', indent=2)
        else:
            output_df.to_csv(args.output, index=False)
        
        print(f"📁 Results saved to: {args.output}")
        print(f"📊 Total unique jobs processed: {len(new_jobs)}")
        
        # Show sample of results
        print("\n📋 Sample of processed jobs:")
        sample_cols = ['employer', 'job_title', 'pay', 'benefits']
        print(output_df[sample_cols].head(3).to_string(index=False))
        
    except Exception as e:
        print(f"❌ Error: {e}")
        sys.exit(1)


def show_stats(storage: JobStorage):
    """Display processing statistics."""
    stats = storage.get_stats()
    
    print("📊 Job Processing Statistics")
    print("=" * 40)
    print(f"Total jobs processed: {stats['total_processed']:,}")
    print(f"Jobs processed last week: {stats['processed_last_week']:,}")
    print()
    
    if stats['top_employers']:
        print("🏢 Top Employers:")
        for employer, count in stats['top_employers']:
            print(f"   {employer}: {count} jobs")
    
    print()


def validate_environment():
    """Validate that required environment variables are set."""
    required_vars = ['ADZUNA_APP_ID', 'ADZUNA_APP_KEY']
    missing_vars = [var for var in required_vars if not os.getenv(var)]
    
    if missing_vars:
        print("❌ Missing required environment variables:")
        for var in missing_vars:
            print(f"   {var}")
        print()
        print("Please set these in your .env file or environment.")
        print("See env.example for the required format.")
        sys.exit(1)
    
    # Check OpenAI key if LLM enrichment is enabled
    if not os.getenv('OPENAI_API_KEY'):
        print("⚠️  Warning: OPENAI_API_KEY not set. LLM enrichment will be skipped.")
        print("   Set this key to enable automatic field inference.")
        print()


if __name__ == "__main__":
    print("🚀 Adzuna Job Intelligence System")
    print("=" * 40)
    
    # Validate environment
    validate_environment()
    
    # Run main function
    main()
