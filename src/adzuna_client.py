"""
Adzuna API client for fetching job listings.
"""
import os
import requests
import time
from typing import List, Dict, Optional
from urllib.parse import quote


class AdzunaClient:
    """Client for interacting with the Adzuna Jobs API."""
    
    BASE_URL = "https://api.adzuna.com/v1/api/jobs/us/search"
    
    def __init__(self, app_id: str, app_key: str):
        """Initialize the Adzuna client with API credentials."""
        self.app_id = app_id
        self.app_key = app_key
        self.session = requests.Session()
    
    def fetch_jobs(self, location: str, distance_miles: int, num_results: int) -> List[Dict]:
        """
        Fetch job listings from Adzuna API.
        
        Args:
            location: Location string (e.g., "Portland, Oregon")
            distance_miles: Search radius in miles
            num_results: Total number of results to fetch
            
        Returns:
            List of job dictionaries with normalized fields
        """
        jobs = []
        results_per_page = min(50, num_results)  # Adzuna max is 50 per page
        pages_needed = (num_results + results_per_page - 1) // results_per_page
        
        for page in range(1, pages_needed + 1):
            try:
                page_jobs = self._fetch_page(location, distance_miles, results_per_page, page)
                jobs.extend(page_jobs)
                
                # Stop if we've got enough results or no more results available
                if len(jobs) >= num_results or len(page_jobs) < results_per_page:
                    break
                    
                # Rate limiting - be respectful to the API
                time.sleep(0.5)
                
            except requests.exceptions.RequestException as e:
                print(f"Error fetching page {page}: {e}")
                break
        
        # Normalize the job data and limit to requested count
        normalized_jobs = [self._normalize_job(job) for job in jobs[:num_results]]
        return normalized_jobs
    
    def _fetch_page(self, location: str, distance_miles: int, results_per_page: int, page: int) -> List[Dict]:
        """Fetch a single page of results from the API."""
        params = {
            'app_id': self.app_id,
            'app_key': self.app_key,
            'where': location,
            'distance': distance_miles,
            'results_per_page': results_per_page,
            'sort_by': 'date',
            'page': page
        }
        
        url = f"{self.BASE_URL}/{page}"
        response = self.session.get(url, params=params, timeout=30)
        response.raise_for_status()
        
        data = response.json()
        return data.get('results', [])
    
    def _normalize_job(self, job: Dict) -> Dict:
        """
        Normalize a job listing from Adzuna API format to our schema.
        
        Args:
            job: Raw job data from Adzuna API
            
        Returns:
            Normalized job dictionary
        """
        # Extract salary information
        salary_min = job.get('salary_min')
        salary_max = job.get('salary_max')
        salary_predicted = job.get('salary_is_predicted', False)
        
        # Format pay field
        pay = self._format_salary(salary_min, salary_max, salary_predicted)
        
        # Extract company name
        company = job.get('company', {})
        employer = company.get('display_name', 'Unknown')
        
        # Extract location
        location = job.get('location', {})
        job_location = location.get('display_name', 'Unknown')
        
        return {
            'employer': employer,
            'job_title': job.get('title', ''),
            'job_description': job.get('description', ''),
            'pay': pay,
            'location': job_location,
            'benefits': None,  # To be filled by LLM
            'training_required': None,  # To be filled by LLM
            'training_provided': None,  # To be filled by LLM
            'listing_id': str(job.get('id', '')),
            'url': job.get('redirect_url', ''),
            'date_posted': job.get('created', ''),
            'raw_data': job  # Keep original data for debugging
        }
    
    def _format_salary(self, salary_min: Optional[float], salary_max: Optional[float], 
                      is_predicted: bool) -> str:
        """Format salary information into a readable string."""
        if not salary_min and not salary_max:
            return 'Not specified'
        
        # Convert to integers for cleaner display
        min_val = int(salary_min) if salary_min else None
        max_val = int(salary_max) if salary_max else None
        
        predicted_note = ' (estimated)' if is_predicted else ''
        
        if min_val and max_val:
            if min_val == max_val:
                return f'${min_val:,}{predicted_note}'
            else:
                return f'${min_val:,}–${max_val:,}{predicted_note}'
        elif min_val:
            return f'${min_val:,}+{predicted_note}'
        elif max_val:
            return f'Up to ${max_val:,}{predicted_note}'
        
        return 'Not specified'


def fetch_jobs(location: str, distance_miles: int, num_results: int) -> List[Dict]:
    """
    Convenience function to fetch jobs using environment variables for credentials.
    
    Args:
        location: Location string (e.g., "Portland, Oregon")
        distance_miles: Search radius in miles
        num_results: Total number of results to fetch
        
    Returns:
        List of normalized job dictionaries
    """
    app_id = os.getenv('ADZUNA_APP_ID')
    app_key = os.getenv('ADZUNA_APP_KEY')
    
    if not app_id or not app_key:
        raise ValueError("ADZUNA_APP_ID and ADZUNA_APP_KEY must be set in environment variables")
    
    client = AdzunaClient(app_id, app_key)
    return client.fetch_jobs(location, distance_miles, num_results)
