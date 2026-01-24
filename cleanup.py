#!/usr/bin/env python3
"""
Cleanup script for Adzuna Job Intelligence System.
Clears the database and CSV files to start fresh.
"""
import os
import sys
import sqlite3
from pathlib import Path
import argparse


def cleanup_database(db_path: str = "job_listings.db"):
    """Remove the SQLite database file."""
    if os.path.exists(db_path):
        try:
            os.remove(db_path)
            print(f"✅ Removed database: {db_path}")
            return True
        except Exception as e:
            print(f"❌ Failed to remove database {db_path}: {e}")
            return False
    else:
        print(f"ℹ️  Database not found: {db_path}")
        return True


def cleanup_csv_files(csv_pattern: str = "*.csv"):
    """Remove CSV files matching the pattern."""
    current_dir = Path(".")
    csv_files = list(current_dir.glob(csv_pattern))
    
    if not csv_files:
        print(f"ℹ️  No CSV files found matching: {csv_pattern}")
        return True
    
    success = True
    for csv_file in csv_files:
        try:
            csv_file.unlink()
            print(f"✅ Removed CSV file: {csv_file}")
        except Exception as e:
            print(f"❌ Failed to remove {csv_file}: {e}")
            success = False
    
    return success


def cleanup_jsonl_files():
    """Remove JSONL storage files."""
    jsonl_files = ["processed_jobs.jsonl"]
    success = True
    
    for jsonl_file in jsonl_files:
        if os.path.exists(jsonl_file):
            try:
                os.remove(jsonl_file)
                print(f"✅ Removed JSONL file: {jsonl_file}")
            except Exception as e:
                print(f"❌ Failed to remove {jsonl_file}: {e}")
                success = False
        else:
            print(f"ℹ️  JSONL file not found: {jsonl_file}")
    
    return success


def cleanup_cache_files():
    """Remove Python cache files."""
    cache_dirs = ["__pycache__", "src/__pycache__"]
    success = True
    
    for cache_dir in cache_dirs:
        if os.path.exists(cache_dir):
            try:
                import shutil
                shutil.rmtree(cache_dir)
                print(f"✅ Removed cache directory: {cache_dir}")
            except Exception as e:
                print(f"❌ Failed to remove {cache_dir}: {e}")
                success = False
    
    return success


def cleanup_listings_folder():
    """Remove the listings folder with scraped content."""
    listings_dir = "listings"
    
    if os.path.exists(listings_dir):
        try:
            import shutil
            shutil.rmtree(listings_dir)
            print(f"✅ Removed listings directory: {listings_dir}")
            return True
        except Exception as e:
            print(f"❌ Failed to remove {listings_dir}: {e}")
            return False
    else:
        print(f"ℹ️  Listings directory not found: {listings_dir}")
        return True


def main():
    """Main cleanup function."""
    parser = argparse.ArgumentParser(description='Clean up Adzuna Job Intelligence System data')
    parser.add_argument('--db-only', action='store_true',
                       help='Only clean the database, keep CSV files')
    parser.add_argument('--csv-only', action='store_true', 
                       help='Only clean CSV files, keep database')
    parser.add_argument('--csv-pattern', default='*.csv',
                       help='Pattern for CSV files to remove (default: *.csv)')
    parser.add_argument('--keep-cache', action='store_true',
                       help='Keep Python cache files')
    parser.add_argument('--dry-run', action='store_true',
                       help='Show what would be deleted without actually deleting')
    parser.add_argument('--yes', '-y', action='store_true',
                       help='Skip confirmation prompt')
    
    args = parser.parse_args()
    
    print("🧹 Adzuna Job Intelligence System Cleanup")
    print("=" * 50)
    
    # Show what will be cleaned
    items_to_clean = []
    
    if not args.csv_only:
        if os.path.exists("job_listings.db"):
            items_to_clean.append("📊 Database: job_listings.db")
        
        jsonl_files = ["processed_jobs.jsonl"]
        for jsonl_file in jsonl_files:
            if os.path.exists(jsonl_file):
                items_to_clean.append(f"📄 JSONL: {jsonl_file}")
        
        if os.path.exists("listings"):
            items_to_clean.append("📁 Scraped content: listings/")
    
    if not args.db_only:
        csv_files = list(Path(".").glob(args.csv_pattern))
        for csv_file in csv_files:
            items_to_clean.append(f"📋 CSV: {csv_file}")
    
    if not args.keep_cache:
        cache_dirs = ["__pycache__", "src/__pycache__"]
        for cache_dir in cache_dirs:
            if os.path.exists(cache_dir):
                items_to_clean.append(f"🗂️  Cache: {cache_dir}")
    
    if not items_to_clean:
        print("✨ Nothing to clean! All files are already gone.")
        return
    
    print("Items to be removed:")
    for item in items_to_clean:
        print(f"  {item}")
    print()
    
    if args.dry_run:
        print("🔍 DRY RUN: No files were actually deleted.")
        return
    
    # Confirmation
    if not args.yes:
        response = input("Are you sure you want to delete these items? (y/N): ")
        if response.lower() not in ['y', 'yes']:
            print("❌ Cleanup cancelled.")
            return
    
    print("🗑️  Starting cleanup...")
    print()
    
    success = True
    
    # Clean database
    if not args.csv_only:
        success &= cleanup_database()
        success &= cleanup_jsonl_files()
    
    # Clean CSV files
    if not args.db_only:
        success &= cleanup_csv_files(args.csv_pattern)
    
    # Clean cache files
    if not args.keep_cache:
        success &= cleanup_cache_files()
    
    # Clean listings folder
    if not args.csv_only:
        success &= cleanup_listings_folder()
    
    print()
    if success:
        print("✅ Cleanup completed successfully!")
        print("🚀 You can now start fresh with: python src/main.py --count 10")
    else:
        print("⚠️  Cleanup completed with some errors.")
        print("   Check the messages above for details.")


if __name__ == "__main__":
    main()
