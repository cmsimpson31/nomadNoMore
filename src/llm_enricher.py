"""
LLM-based field enrichment for job listings.
"""
import os
import json
import time
from typing import Dict, List, Optional
import pandas as pd
from openai import OpenAI


class LLMEnricher:
    """Enriches job listings with missing fields using LLM inference."""
    
    PROMPT_TEMPLATE = """You are extracting structured job data.

Given the job information below, return JSON with:
- benefits
- training_required  
- training_provided
- company_homepage

For company_homepage, provide the main business website URL (not job boards or application pages).
Examples: "https://nike.com", "https://providence.org", "https://intel.com"

Only fill a field if you are at least 80% confident in your inference.
Otherwise, return "NA".

Company: {company}
Job Title: {job_title}
Job Description: {description}

Return only valid JSON with no additional text."""

    def __init__(self, api_key: str, model: str = "gpt-3.5-turbo"):
        """Initialize the LLM enricher with OpenAI API key."""
        self.client = OpenAI(api_key=api_key)
        self.model = model
    
    def enrich_jobs(self, jobs: List[Dict]) -> List[Dict]:
        """
        Enrich a list of job dictionaries with LLM-inferred fields.
        
        Args:
            jobs: List of job dictionaries
            
        Returns:
            List of enriched job dictionaries
        """
        enriched_jobs = []
        
        for i, job in enumerate(jobs):
            try:
                print(f"Enriching job {i+1}/{len(jobs)}: {job.get('job_title', 'Unknown')}")
                enriched_job = self._enrich_single_job(job)
                enriched_jobs.append(enriched_job)
                
                # Rate limiting for API calls
                time.sleep(0.1)
                
            except Exception as e:
                print(f"Error enriching job {i+1}: {e}")
                # Return job with NA values for missing fields
                job.update({
                    'benefits': 'NA',
                    'training_required': 'NA', 
                    'training_provided': 'NA'
                })
                enriched_jobs.append(job)
        
        return enriched_jobs
    
    def _enrich_single_job(self, job: Dict) -> Dict:
        """Enrich a single job with LLM-inferred fields."""
        description = job.get('job_description', '')
        company = job.get('employer', '')
        job_title = job.get('job_title', '')
        
        # Skip enrichment if no description
        if not description or len(description.strip()) < 50:
            job.update({
                'benefits': 'NA',
                'training_required': 'NA',
                'training_provided': 'NA',
                'company_homepage': ''
            })
            return job
        
        # Call LLM for inference
        inferred_data = self._call_llm(company, job_title, description)
        
        # Update job with inferred fields
        job.update({
            'benefits': inferred_data.get('benefits', 'NA'),
            'training_required': inferred_data.get('training_required', 'NA'),
            'training_provided': inferred_data.get('training_provided', 'NA'),
            'company_homepage': inferred_data.get('company_homepage', 'NA')
        })
        
        return job
    
    def _call_llm(self, company: str, job_title: str, description: str) -> Dict:
        """
        Call the LLM to infer missing fields from job information.
        
        Args:
            company: Company/employer name
            job_title: Job title
            description: Job description text
            
        Returns:
            Dictionary with inferred fields
        """
        try:
            # Truncate very long descriptions to avoid token limits
            max_chars = 3000
            if len(description) > max_chars:
                description = description[:max_chars] + "..."
            
            prompt = self.PROMPT_TEMPLATE.format(
                company=company,
                job_title=job_title,
                description=description
            )
            
            response = self.client.chat.completions.create(
                model=self.model,
                messages=[
                    {"role": "system", "content": "You are a helpful assistant that extracts structured job data."},
                    {"role": "user", "content": prompt}
                ],
                temperature=0.1,  # Low temperature for consistent results
                max_tokens=200
            )
            
            content = response.choices[0].message.content.strip()
            
            # Parse JSON response
            try:
                parsed_data = json.loads(content)
                return self._validate_response(parsed_data)
            except json.JSONDecodeError:
                print(f"Invalid JSON response: {content}")
                return {'benefits': 'NA', 'training_required': 'NA', 'training_provided': 'NA', 'company_homepage': ''}
                
        except Exception as e:
            print(f"LLM API error: {e}")
            return {'benefits': 'NA', 'training_required': 'NA', 'training_provided': 'NA', 'company_homepage': ''}
    
    def _validate_response(self, data: Dict) -> Dict:
        """
        Validate and clean the LLM response.
        
        Args:
            data: Raw LLM response data
            
        Returns:
            Validated response with required fields
        """
        validated = {}
        
        for field in ['benefits', 'training_required', 'training_provided', 'company_homepage']:
            value = data.get(field, 'NA')
            
            # Clean up the value
            if isinstance(value, str):
                value = value.strip()
                # Convert empty strings to NA
                if not value or value.lower() in ['none', 'n/a', 'not specified', 'unknown']:
                    value = 'NA'
                
                # Special validation for company_homepage
                if field == 'company_homepage':
                    if value == 'NA' or not value:
                        value = ''  # Leave blank instead of NA
                    elif not value.startswith(('http://', 'https://')):
                        if '.' in value:  # Looks like a domain
                            value = f'https://{value}'
                        else:
                            value = ''  # Leave blank if not a valid URL
            else:
                value = 'NA'
            
            validated[field] = value
        
        return validated


def enrich_fields(df: pd.DataFrame) -> pd.DataFrame:
    """
    Convenience function to enrich a DataFrame of jobs using environment variables.
    
    Args:
        df: DataFrame with job data
        
    Returns:
        DataFrame with enriched fields
    """
    api_key = os.getenv('OPENAI_API_KEY')
    
    if not api_key:
        print("Warning: OPENAI_API_KEY not found. Skipping LLM enrichment.")
        # Fill with NA values (except company_homepage which stays blank)
        df['benefits'] = 'NA'
        df['training_required'] = 'NA'
        df['training_provided'] = 'NA'
        df['company_homepage'] = ''
        return df
    
    enricher = LLMEnricher(api_key)
    jobs_list = df.to_dict('records')
    enriched_jobs = enricher.enrich_jobs(jobs_list)
    
    return pd.DataFrame(enriched_jobs)

