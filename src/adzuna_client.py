"""
Adzuna API client for fetching job listings.
"""
import os
import requests
import time
import uuid
from pathlib import Path
from typing import List, Dict, Optional
from urllib.parse import quote
from urllib.parse import urlparse
from bs4 import BeautifulSoup
import re
from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from webdriver_manager.chrome import ChromeDriverManager
import undetected_chromedriver as uc


class AdzunaClient:
    """Client for interacting with the Adzuna Jobs API."""
    
    BASE_URL = "https://api.adzuna.com/v1/api/jobs/us/search"
    
    def __init__(self, app_id: str, app_key: str):
        """Initialize the Adzuna client with API credentials."""
        self.app_id = app_id
        self.app_key = app_key
        self.session = requests.Session()
        self.driver = None  # Will be initialized when needed
    
    def fetch_jobs(self, location: str, distance_miles: int, num_results: int, resolve_urls: bool = False, seen_ids: set = None, scrape_descriptions: bool = True, exclude_keywords: list = None) -> List[Dict]:
        """
        Fetch job listings from Adzuna API until we get the requested number of NEW unique jobs.
        
        Args:
            location: Location string (e.g., "Portland, Oregon")
            distance_miles: Search radius in miles
            num_results: Total number of NEW unique results to fetch
            resolve_urls: Whether to resolve redirect URLs
            seen_ids: Set of previously seen job IDs to filter out
            
        Returns:
            List of NEW job dictionaries with normalized fields
        """
        if seen_ids is None:
            seen_ids = set()
        if exclude_keywords is None:
            exclude_keywords = []
        
        # Convert exclude keywords to lowercase for case-insensitive matching
        exclude_keywords = [keyword.lower() for keyword in exclude_keywords]
        
        new_jobs = []
        page = 1
        results_per_page = 50  # Adzuna max per page
        # No arbitrary page limit - keep going until we get the requested number or run out of jobs
        
        # For large batches (>100), process each page immediately to keep browser session alive
        process_per_page = num_results > 100
        
        if exclude_keywords:
            print(f"Searching for {num_results} new unique jobs (excluding: {', '.join(exclude_keywords)})...")
        else:
            print(f"Searching for {num_results} new unique jobs...")
        
        if process_per_page:
            print("Large batch detected - will process each page immediately to maintain browser session")
            print(f"TARGET: {num_results} unique jobs")
        
        # Initialize browser once for the entire batch if doing per-page processing
        if process_per_page and resolve_urls and scrape_descriptions:
            self._init_browser()
        
        try:
            while len(new_jobs) < num_results:
                try:
                    print(f"  Fetching page {page}...")
                    page_jobs = self._fetch_page(location, distance_miles, results_per_page, page, exclude_keywords)
                    
                    if not page_jobs:
                        print(f"  No more jobs available (page {page} returned 0 results)")
                        break
                    
                    # Normalize jobs and filter out duplicates
                    normalized_page_jobs = [self._normalize_job(job) for job in page_jobs]
                    
                    # Filter out jobs we've already seen (API already excluded keywords)
                    page_new_jobs = [job for job in normalized_page_jobs if job['listing_id'] not in seen_ids]
                    
                    if exclude_keywords:
                        print(f"  Page {page}: Found {len(page_jobs)} jobs (API excluded: {', '.join(exclude_keywords)}), {len(page_new_jobs)} are new")
                    else:
                        print(f"  Page {page}: Found {len(page_jobs)} jobs, {len(page_new_jobs)} are new")
                    
                    # For large batches, process URLs and scraping immediately per page
                    if process_per_page and resolve_urls and page_new_jobs:
                        print(f"  Processing URLs and scraping for page {page} jobs...")
                        processed_page_jobs = self._resolve_job_urls_with_open_browser(page_new_jobs, scrape_descriptions)
                        new_jobs.extend(processed_page_jobs)
                        
                        # Try to sync database to CSV immediately (continue if fails due to file being open)
                        # Note: Database saves happen per individual job in _resolve_job_urls_with_open_browser
                        try:
                            self._sync_database_to_csv('adzuna_results.csv')
                            print(f"  Synced database to CSV after page {page}")
                        except Exception as e:
                            print(f"  CSV sync failed (file may be open): {str(e)[:50]}... - continuing anyway")
                        
                        # Show overall progress
                        print(f"  PROGRESS: {len(new_jobs)}/{num_results} jobs collected ({len(new_jobs)/num_results*100:.1f}%)")
                    else:
                        # Add new jobs to our collection for batch processing later
                        new_jobs.extend(page_new_jobs)
                    
                    # Add these job IDs to seen_ids to avoid duplicates within this batch
                    for job in page_new_jobs:
                        seen_ids.add(job['listing_id'])
                    
                    # If we got fewer results than requested per page, we've reached the end
                    if len(page_jobs) < results_per_page:
                        print(f"  Reached end of available jobs (page {page} had only {len(page_jobs)} jobs)")
                        print(f"  STOPPING: No more jobs available from Adzuna API")
                        break
                    
                    page += 1
                    
                    # Rate limiting - be respectful to the API
                    time.sleep(0.5)
                    
                except requests.exceptions.RequestException as e:
                    print(f"API Error on page {page}: {e}")
                    break
        
        finally:
            # Close browser if we opened it for per-page processing
            if process_per_page and resolve_urls and scrape_descriptions:
                self._close_browser()
        
        # Check why we stopped
        if len(new_jobs) >= num_results:
            print(f"  STOPPING: Reached target of {num_results} jobs")
        else:
            print(f"  STOPPING: No more jobs available from Adzuna API")
            print(f"  Found {len(new_jobs)} total jobs (requested {num_results})")
            if exclude_keywords:
                print(f"  Consider removing exclude keywords or increasing search radius for more results")
        
        # Limit to exactly the number requested
        final_jobs = new_jobs[:num_results]
        
        print(f"Collected {len(final_jobs)} new unique jobs from {page-1} pages")
        
        # For small batches (<= 100), do batch processing at the end
        if not process_per_page and final_jobs and resolve_urls:
            final_jobs = self._resolve_job_urls(final_jobs, scrape_descriptions)
        
        return final_jobs
    
    def _fetch_page(self, location: str, distance_miles: int, results_per_page: int, page: int, exclude_keywords: list = None) -> List[Dict]:
        """Fetch a single page of results from the API."""
        params = {
            'app_id': self.app_id,
            'app_key': self.app_key,
            'results_per_page': results_per_page,
            'sort_by': 'date'
        }
        
        # Add location parameter if provided
        if location:
            params['where'] = location
        
        # Add distance if specified (convert miles to kilometers)
        if distance_miles:
            distance_km = int(distance_miles * 1.60934)  # Convert miles to km
            params['distance'] = distance_km
        
        # Add exclude keywords to API call
        if exclude_keywords:
            params['what_exclude'] = ' '.join(exclude_keywords)
        
        url = f"{self.BASE_URL}/{page}"
        
        response = self.session.get(url, params=params, timeout=30)
        
        if response.status_code != 200:
            error_msg = f"API Error {response.status_code}: {response.text[:200]}..."
            if response.status_code == 401:
                error_msg += " (Check API credentials)"
            elif response.status_code == 403:
                error_msg += " (API key not activated or insufficient permissions)"
            elif response.status_code == 400:
                error_msg += " (Invalid parameters)"
            elif response.status_code == 429:
                error_msg += " (Rate limit exceeded)"
            raise requests.exceptions.RequestException(error_msg)
        
        response.raise_for_status()
        data = response.json()
        return data.get('results', [])
    
    def _clean_text(self, text: str) -> str:
        """Clean text for CSV-friendly output."""
        if not text:
            return ''
        
        # First, normalize Unicode characters to their closest ASCII equivalents
        import unicodedata
        text = unicodedata.normalize('NFKD', text)
        
        # Replace problematic Unicode characters with ASCII equivalents
        replacements = {
            # Common Unicode characters
            '–': '-',  # em dash
            '—': '-',  # en dash  
            ''': "'",  # left single quote
            ''': "'",  # right single quote
            '"': '"',  # left double quote
            '"': '"',  # right double quote
            '…': '...',  # ellipsis
            '\u00a0': ' ',  # non-breaking space
            '\u2013': '-',  # en dash
            '\u2014': '-',  # em dash
            '\u2018': "'",  # left single quotation mark
            '\u2019': "'",  # right single quotation mark
            '\u201c': '"',  # left double quotation mark
            '\u201d': '"',  # right double quotation mark
            '\u2026': '...',  # horizontal ellipsis
            '\u00ae': '(R)',  # registered trademark
            '\u00a9': '(C)',  # copyright
            '\u2122': '(TM)',  # trademark
            '\u00b0': ' degrees',  # degree symbol
            '\u00b1': '+/-',  # plus-minus
            '\u00d7': 'x',  # multiplication sign
            '\u00f7': '/',  # division sign
            
            # CSV problematic characters
            '\n': ' ',  # newlines to spaces
            '\r': ' ',  # carriage returns to spaces
            '\t': ' ',  # tabs to spaces
            '"': "'",   # double quotes to single quotes (CSV safer)
        }
        
        for unicode_char, ascii_char in replacements.items():
            text = text.replace(unicode_char, ascii_char)
        
        # Remove any remaining non-ASCII characters but preserve content
        # Try to convert to ASCII, keeping as much as possible
        try:
            # First try to encode as latin-1 then decode as ascii with errors ignored
            text = text.encode('latin-1', errors='ignore').decode('latin-1')
            text = text.encode('ascii', errors='ignore').decode('ascii')
        except:
            # Fallback: just remove non-ASCII characters
            text = ''.join(char for char in text if ord(char) < 128)
        
        # Clean up excessive whitespace
        import re
        text = re.sub(r'\s+', ' ', text)
        
        return text.strip()
    
    def _format_content_for_file(self, content: str) -> str:
        """Format scraped content for readable file output with proper line wrapping."""
        if not content:
            return ''
        
        # Simple but effective approach: wrap text at specified width
        import textwrap
        
        # First, clean up the content
        content = re.sub(r'\s+', ' ', content.strip())
        
        # Split by common section markers and format
        sections = re.split(r'(?i)\b(job description|responsibilities|requirements|qualifications|benefits|about the company|company overview|apply|contact)\b', content)
        
        formatted_lines = []
        
        for i, section in enumerate(sections):
            section = section.strip()
            if not section:
                continue
            
            # Check if this is a section header
            if section.lower() in ['job description', 'responsibilities', 'requirements', 'qualifications', 'benefits', 'about the company', 'company overview', 'apply', 'contact']:
                # Add section header with spacing
                formatted_lines.append('')  # Empty line before
                formatted_lines.append(f"=== {section.upper()} ===")
                formatted_lines.append('')  # Empty line after
            else:
                # Regular content - wrap at 120 characters per line
                wrapped_text = textwrap.fill(section, width=120, break_long_words=False, break_on_hyphens=False)
                formatted_lines.append(wrapped_text)
                
                # Add some spacing between major content blocks
                if len(section) > 200:  # Large content block
                    formatted_lines.append('')
        
        # Join all lines
        formatted_text = '\n'.join(formatted_lines)
        
        # Clean up excessive empty lines (more than 2 consecutive)
        formatted_text = re.sub(r'\n{3,}', '\n\n', formatted_text)
        
        return formatted_text.strip()
    
    def _init_browser(self):
        """Initialize Chrome WebDriver for URL resolution and scraping."""
        if self.driver is not None:
            return  # Already initialized
        
        try:
            print("Initializing undetected Chrome browser for URL resolution...")
            
            # Use undetected-chromedriver which is much better at bypassing bot detection
            options = uc.ChromeOptions()
            
            # Keep it visible to see what's happening
            # options.add_argument('--headless')
            
            # Minimal options to avoid detection
            options.add_argument('--no-first-run')
            options.add_argument('--no-service-autorun')
            options.add_argument('--password-store=basic')
            
            # Initialize undetected Chrome
            self.driver = uc.Chrome(options=options, version_main=None)
            self.driver.set_page_load_timeout(30)
            
            # Visit Adzuna main page first to establish a legitimate session
            print("Establishing session with Adzuna...")
            self.driver.get("https://www.adzuna.com/")
            time.sleep(5)  # Longer wait to seem more human
            
            # Accept any cookies or terms if present
            try:
                cookie_buttons = self.driver.find_elements(By.XPATH, "//button[contains(text(), 'Accept') or contains(text(), 'OK') or contains(text(), 'Continue') or contains(text(), 'Agree')]")
                if cookie_buttons:
                    print("Accepting cookies...")
                    cookie_buttons[0].click()
                    time.sleep(3)
            except Exception as e:
                print(f"No cookie banner found: {str(e)[:30]}...")
            
            print("Undetected Chrome browser initialized successfully.")
            
        except Exception as e:
            print(f"Failed to initialize browser: {e}")
            self.driver = None
    
    def _close_browser(self):
        """Close the Chrome WebDriver."""
        if self.driver:
            try:
                self.driver.quit()
                self.driver = None
                print("Chrome browser closed.")
            except Exception as e:
                print(f"Error closing browser: {e}")
    
    def _save_scraped_content(self, content: str, url: str) -> str:
        """
        Save scraped content to a unique folder.
        
        Args:
            content: The scraped job description content
            url: The source URL
            
        Returns:
            The unique folder ID (UID) where content was saved
        """
        try:
            # Generate unique folder ID
            folder_uid = str(uuid.uuid4())[:8]  # Use first 8 chars of UUID
            
            # Create listings directory if it doesn't exist
            listings_dir = Path("listings")
            listings_dir.mkdir(exist_ok=True)
            
            # Create unique folder for this scrape
            scrape_folder = listings_dir / folder_uid
            scrape_folder.mkdir(exist_ok=True)
            
            # Save the scraped content with proper formatting
            scrape_file = scrape_folder / "scrape.txt"
            with open(scrape_file, 'w', encoding='utf-8') as f:
                f.write(f"Source URL: {url}\n")
                f.write(f"Scraped at: {time.strftime('%Y-%m-%d %H:%M:%S')}\n")
                f.write(f"Content Length: {len(content)} characters\n")
                f.write("=" * 80 + "\n\n")
                
                # Format the content for readability
                formatted_content = self._format_content_for_file(content)
                f.write(formatted_content)
            
            # Also save metadata
            metadata_file = scrape_folder / "metadata.txt"
            with open(metadata_file, 'w', encoding='utf-8') as f:
                f.write(f"URL: {url}\n")
                f.write(f"Scraped: {time.strftime('%Y-%m-%d %H:%M:%S')}\n")
                f.write(f"Content Length: {len(content)} characters\n")
                f.write(f"Folder UID: {folder_uid}\n")
            
            return folder_uid
            
        except Exception as e:
            print(f"    Error saving scraped content: {e}")
            return ''
    
    def _scrape_job_description(self, url: str, save_to_file: bool = True) -> tuple[str, str]:
        """
        Scrape the full job description from a job posting URL.
        
        Args:
            url: The job posting URL
            save_to_file: Whether to save the scraped content to a file
            
        Returns:
            Tuple of (full_description, scrape_folder_uid) or ('', '') if scraping fails
        """
        if not url:
            return '', ''
        
        try:
            headers = {
                'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
                'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8',
                'Accept-Language': 'en-US,en;q=0.9',
                'Accept-Encoding': 'gzip, deflate, br',
                'Connection': 'keep-alive',
                'Upgrade-Insecure-Requests': '1',
                'Sec-Fetch-Dest': 'document',
                'Sec-Fetch-Mode': 'navigate',
                'Sec-Fetch-Site': 'none',
                'Cache-Control': 'max-age=0'
            }
            
            response = requests.get(url, headers=headers, timeout=15)
            response.raise_for_status()
            
            soup = BeautifulSoup(response.content, 'lxml')
            
            # Common selectors for job descriptions across different sites
            description_selectors = [
                # Adzuna (try these first since many URLs stay on Adzuna)
                '.advert-details',
                '.job-description',
                '.advert-description',
                '#job-description',
                '.description',
                
                # Indeed
                '.jobsearch-JobComponent-description',
                '#jobDescriptionText',
                '.jobsearch-jobDescriptionText',
                
                # LinkedIn
                '.show-more-less-html__markup',
                '.jobs-description__content',
                
                # ZipRecruiter
                '.job_description',
                '.jobDescriptionSection',
                
                # Glassdoor
                '.jobDescriptionContent',
                '#JobDescriptionContainer',
                
                # Monster
                '.job-description',
                
                # CareerBuilder
                '.job-text',
                
                # Company career pages (common patterns)
                '[class*="job-description"]',
                '[class*="description"]',
                '[id*="description"]',
                '.content',
                '.job-content',
                '.position-description',
                '.role-description',
                
                # Generic fallbacks
                'main',
                '.main-content',
                'article'
            ]
            
            description_text = ''
            
            for selector in description_selectors:
                elements = soup.select(selector)
                if elements:
                    # Get the largest text block (likely the main description)
                    largest_element = max(elements, key=lambda x: len(x.get_text()))
                    description_text = largest_element.get_text(separator=' ', strip=True)
                    if len(description_text) > 200:  # Only use if substantial content
                        break
            
            # If no good description found, try to extract from page text
            if len(description_text) < 200:
                # Remove script and style elements
                for script in soup(["script", "style", "nav", "header", "footer"]):
                    script.decompose()
                
                # Get all text and look for job-related content
                page_text = soup.get_text(separator=' ', strip=True)
                
                # Look for common job description patterns
                job_patterns = [
                    r'(?i)job description[:\s]+(.*?)(?=responsibilities|requirements|qualifications|benefits|apply|contact|$)',
                    r'(?i)position summary[:\s]+(.*?)(?=responsibilities|requirements|qualifications|benefits|apply|contact|$)',
                    r'(?i)role description[:\s]+(.*?)(?=responsibilities|requirements|qualifications|benefits|apply|contact|$)',
                ]
                
                for pattern in job_patterns:
                    match = re.search(pattern, page_text, re.DOTALL)
                    if match:
                        description_text = match.group(1).strip()
                        if len(description_text) > 200:
                            break
            
            # Clean up the description
            if description_text:
                # Remove excessive whitespace
                description_text = re.sub(r'\s+', ' ', description_text)
                
                scrape_uid = ''
                
                # Save to file if requested
                if save_to_file:
                    scrape_uid = self._save_scraped_content(description_text, url)
                
                print(f"    Scraped {len(description_text)} chars from {url[:50]}...")
                if scrape_uid:
                    print(f"    Saved to folder: {scrape_uid}")
                
                return description_text, scrape_uid
            else:
                print(f"    No description found on {url[:50]}...")
                return '', ''
                
        except requests.exceptions.RequestException as e:
            print(f"    Failed to scrape {url[:50]}...: {str(e)[:50]}...")
            return '', ''
        except Exception as e:
            print(f"    Error scraping {url[:50]}...: {str(e)[:50]}...")
            return '', ''
    
    def _resolve_url_with_browser(self, redirect_url: str) -> tuple[str, str]:
        """
        Use browser to resolve URL and scrape content.
        
        Args:
            redirect_url: The Adzuna redirect URL
            
        Returns:
            Tuple of (final_url, scraped_content)
        """
        if not redirect_url:
            return '', ''
        
        if not self.driver:
            self._init_browser()
            if not self.driver:
                return redirect_url, ''  # Fallback if browser fails
        
        try:
            print(f"  Opening in browser: {redirect_url[:50]}...")
            
            # Navigate to the URL
            self.driver.get(redirect_url)
            
            # Wait a bit for any redirects or JavaScript to execute
            time.sleep(5)  # Longer wait
            
            # Try to interact with the page to seem more human
            try:
                # Scroll down a bit
                self.driver.execute_script("window.scrollTo(0, 300);")
                time.sleep(1)
                
                # Look for any "Continue" or "Apply" buttons that might trigger redirects
                continue_buttons = self.driver.find_elements(By.XPATH, "//a[contains(text(), 'Continue') or contains(text(), 'Apply') or contains(text(), 'View Job')]")
                if continue_buttons:
                    print(f"    Found {len(continue_buttons)} action buttons, clicking first one...")
                    continue_buttons[0].click()
                    time.sleep(3)  # Wait for redirect after click
                    
            except Exception as e:
                print(f"    No action buttons found or click failed: {str(e)[:30]}...")
            
            # Get the final URL after redirects
            final_url = self.driver.current_url
            
            # Get the page content
            page_source = self.driver.page_source
            
            # Parse with BeautifulSoup
            soup = BeautifulSoup(page_source, 'lxml')
            
            # Check if we hit a sign-in page (Google OAuth or similar)
            page_title = soup.find('title')
            title_text = page_title.get_text() if page_title else ""
            body = soup.find('body')
            body_text = body.get_text(separator=' ', strip=True) if body else ""
            
            # Detect authentication/sign-in pages
            signin_indicators = [
                'sign in with google',
                'accounts.google.com',
                'oauth',
                'authentication required',
                'login required',
                'before using this app',
                'privacy policy and terms of service'
            ]
            
            is_signin_page = any(indicator in title_text.lower() or indicator in body_text.lower() 
                               for indicator in signin_indicators)
            
            if is_signin_page:
                print(f"    🚨 AUTHENTICATION REQUIRED: Detected sign-in page")
                print(f"    Page title: {title_text[:50]}...")
                print(f"    URL: {final_url[:80]}...")
                print(f"    ")
                print(f"    ⏸️  PAUSING PROCESS - Manual intervention needed")
                print(f"    Please:")
                print(f"    1. Complete the sign-in process in the browser")
                print(f"    2. Wait for the job page to load")
                print(f"    3. Press ENTER to continue processing")
                print(f"    4. Or press Ctrl+C to stop")
                
                # Wait for user input
                try:
                    input("    Press ENTER when ready to continue...")
                    print(f"    Continuing processing...")
                    
                    # Get the page content again after user intervention
                    time.sleep(2)
                    page_source = self.driver.page_source
                    soup = BeautifulSoup(page_source, 'lxml')
                    
                except KeyboardInterrupt:
                    print(f"    Process stopped by user")
                    raise Exception("Process stopped by user during authentication")
            
            # Try to extract job description
            description_text = self._extract_description_from_soup(soup)
            
            if final_url != redirect_url:
                print(f"    Redirected to: {final_url[:60]}...")
            else:
                print(f"    Stayed at: {final_url[:60]}...")
            
            if description_text:
                print(f"    Found description: {len(description_text)} chars")
            else:
                print(f"    No description found. Page title: {title_text[:50]}...")
                if body_text:
                    print(f"    Page content sample: {body_text[:200]}...")
            
            return final_url, description_text
            
        except Exception as e:
            error_msg = str(e)
            print(f"    Browser error: {error_msg[:50]}...")
            
            # Check if this is a session error that needs manual intervention
            session_errors = [
                'invalid session id',
                'session not created',
                'chrome not reachable',
                'session deleted',
                'no such session'
            ]
            
            is_session_error = any(error in error_msg.lower() for error in session_errors)
            
            if is_session_error:
                print(f"    🚨 BROWSER SESSION ERROR: {error_msg[:100]}...")
                print(f"    ")
                print(f"    ⏸️  PAUSING PROCESS - Manual browser restart needed")
                print(f"    Please:")
                print(f"    1. Close any existing Chrome windows")
                print(f"    2. Press ENTER to restart browser")
                print(f"    3. Complete any authentication if prompted")
                print(f"    4. Or press Ctrl+C to stop processing")
                
                # Wait for user input
                try:
                    input("    Press ENTER to restart browser and continue...")
                    print(f"    Restarting browser...")
                    
                    # Close the broken browser
                    try:
                        self.driver.quit()
                    except:
                        pass
                    self.driver = None
                    
                    # Reinitialize browser
                    self._init_browser()
                    if self.driver:
                        print(f"    Browser restarted successfully, retrying job...")
                        # Retry the same URL
                        return self._resolve_url_with_browser(redirect_url)
                    else:
                        print(f"    FATAL: Could not restart browser")
                        raise Exception("Browser restart failed after manual intervention")
                        
                except KeyboardInterrupt:
                    print(f"    Process stopped by user")
                    raise Exception("Process stopped by user during browser restart")
            else:
                # For other errors, try automatic restart once
                print(f"    Attempting automatic browser restart...")
                try:
                    self.driver.quit()
                except:
                    pass
                self.driver = None
                
                self._init_browser()
                if self.driver:
                    print(f"    Browser restarted automatically, retrying...")
                    return self._resolve_url_with_browser(redirect_url)
                else:
                    print(f"    FATAL: Automatic restart failed")
                    raise Exception("Browser restart failed - cannot continue processing")
    
    def _extract_description_from_soup(self, soup: BeautifulSoup) -> str:
        """Extract job description from BeautifulSoup object - aggressive content extraction."""
        
        # First, try specific job description selectors
        description_selectors = [
            # Adzuna specific
            '.advert-details',
            '.job-description', 
            '.advert-description',
            '#job-description',
            '.description',
            '.job-details',
            '.job-content',
            
            # Indeed
            '.jobsearch-JobComponent-description',
            '#jobDescriptionText',
            '.jobsearch-jobDescriptionText',
            
            # LinkedIn
            '.show-more-less-html__markup',
            '.jobs-description__content',
            
            # ZipRecruiter
            '.job_description',
            '.jobDescriptionSection',
            
            # Glassdoor
            '.jobDescriptionContent',
            '#JobDescriptionContainer',
            
            # Monster
            '.job-description',
            
            # CareerBuilder
            '.job-text',
            
            # Company career pages
            '[class*="job-description"]',
            '[class*="description"]',
            '[id*="description"]',
            '.position-description',
            '.role-description',
        ]
        
        description_text = ''
        
        # Try each selector and collect ALL matching content
        all_content_pieces = []
        
        for selector in description_selectors:
            elements = soup.select(selector)
            for element in elements:
                text = element.get_text(separator=' ', strip=True)
                if len(text) > 50:  # Only substantial content
                    all_content_pieces.append(text)
                    print(f"    Found {len(text)} chars with selector: {selector}")
        
        # If we found specific content, combine ALL pieces instead of just the largest
        if all_content_pieces:
            # Combine all unique content pieces
            unique_pieces = []
            for piece in all_content_pieces:
                # Only add if it's not a substring of existing content
                if not any(piece in existing for existing in unique_pieces):
                    unique_pieces.append(piece)
            
            description_text = ' '.join(unique_pieces)
            print(f"    Combined {len(unique_pieces)} content pieces into {len(description_text)} chars")
        
        # If still not enough content, be more aggressive
        if len(description_text) < 500:
            print(f"    Trying aggressive content extraction...")
            
            # Remove unwanted elements but keep more content
            for unwanted in soup(["script", "style", "nav", "header", "footer", "aside", "form", "input", "button"]):
                unwanted.decompose()
            
            # Get ALL text content from the page and filter intelligently
            all_divs = soup.find_all(['div', 'section', 'article', 'main', 'p'])
            
            content_candidates = []
            for element in all_divs:
                text = element.get_text(separator=' ', strip=True)
                if len(text) > 100:  # Only substantial content
                    content_candidates.append(text)
            
            if content_candidates:
                # Sort by length and take the longest pieces
                content_candidates.sort(key=len, reverse=True)
                
                # Combine the top content pieces
                combined_content = []
                total_length = 0
                
                for content in content_candidates[:5]:  # Take top 5 longest pieces
                    # Skip if it's mostly contained in existing content
                    if not any(content[:100] in existing[:100] for existing in combined_content):
                        combined_content.append(content)
                        total_length += len(content)
                        if total_length > 8000:  # Stop if we have enough content
                            break
                
                if combined_content:
                    description_text = ' '.join(combined_content)
                    print(f"    Aggressive extraction: {len(combined_content)} pieces, {len(description_text)} total chars")
        
        # Clean up and format the description
        if description_text:
            # Remove excessive whitespace
            description_text = re.sub(r'\s+', ' ', description_text)
            
            # Remove common navigation/UI text that's not job-related
            cleanup_patterns = [
                r'(?i)sign in.*?continue to.*?email or phone.*?forgot email.*?',
                r'(?i)cookie.*?policy.*?terms.*?service.*?',
                r'(?i)home.*?jobs.*?search.*?browse.*?',
                r'(?i)navigation.*?menu.*?',
                r'(?i)footer.*?copyright.*?',
            ]
            
            for pattern in cleanup_patterns:
                description_text = re.sub(pattern, '', description_text, flags=re.DOTALL)
            
            # Remove extra whitespace again after cleanup
            description_text = re.sub(r'\s+', ' ', description_text).strip()
            
            # Don't limit length too aggressively - keep more content
            if len(description_text) > 10000:
                description_text = description_text[:10000] + '...'
            
            return description_text
        
        return ''
    
    def _resolve_url(self, redirect_url: str) -> str:
        """
        Follow redirects to get the final destination URL.
        
        Args:
            redirect_url: The Adzuna redirect URL
            
        Returns:
            Final destination URL or original URL if resolution fails
        """
        if not redirect_url:
            return ''
        
        # Always try to resolve URLs - even /details/ might redirect in some cases
        
        try:
            # Use GET request with browser-like headers to follow all redirects
            headers = {
                'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
                'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8',
                'Accept-Language': 'en-US,en;q=0.9',
                'Accept-Encoding': 'gzip, deflate, br',
                'Connection': 'keep-alive',
                'Upgrade-Insecure-Requests': '1',
                'Sec-Fetch-Dest': 'document',
                'Sec-Fetch-Mode': 'navigate',
                'Sec-Fetch-Site': 'none',
                'Cache-Control': 'max-age=0'
            }
            
            # Create a session to handle cookies and maintain state
            session = requests.Session()
            session.headers.update(headers)
            
            # For /land/ad/ URLs, we need to handle them specially as they may use JavaScript redirects
            if '/land/ad/' in redirect_url:
                # Try to get the redirect without following automatically first
                response = session.get(redirect_url, allow_redirects=False, timeout=20)
                
                # Check for HTTP redirects
                if response.status_code in [301, 302, 303, 307, 308]:
                    location_header = response.headers.get('Location')
                    if location_header:
                        print(f"  HTTP redirect to: {location_header[:60]}...")
                        session.close()
                        return location_header
                
                # If no HTTP redirect, the URL might use JavaScript or be blocked
                # Try to extract the destination URL from the page content
                try:
                    response = session.get(redirect_url, allow_redirects=True, timeout=20)
                    if response.status_code == 403:
                        print(f"  403 Forbidden - Adzuna blocking direct access")
                        session.close()
                        return redirect_url  # Return original URL
                    
                    # Look for redirect URLs in the page content
                    soup = BeautifulSoup(response.content, 'lxml')
                    
                    # Look for meta refresh redirects
                    meta_refresh = soup.find('meta', attrs={'http-equiv': 'refresh'})
                    if meta_refresh and meta_refresh.get('content'):
                        content = meta_refresh.get('content')
                        if 'url=' in content.lower():
                            redirect_to = content.split('url=', 1)[1]
                            print(f"  Meta refresh to: {redirect_to[:60]}...")
                            session.close()
                            return redirect_to
                    
                    # Look for JavaScript redirects
                    scripts = soup.find_all('script')
                    for script in scripts:
                        if script.string:
                            # Look for window.location or document.location redirects
                            if 'window.location' in script.string or 'document.location' in script.string:
                                # Try to extract URL from JavaScript
                                import re
                                url_match = re.search(r'(?:window\.location|document\.location)(?:\.href)?\s*=\s*["\']([^"\']+)["\']', script.string)
                                if url_match:
                                    js_redirect = url_match.group(1)
                                    print(f"  JavaScript redirect to: {js_redirect[:60]}...")
                                    session.close()
                                    return js_redirect
                    
                    response = requests.Response()  # Create dummy response for the rest of the code
                    response.url = redirect_url
                    
                except Exception as e:
                    print(f"  Error handling /land/ad/ URL: {str(e)[:50]}...")
                    session.close()
                    return redirect_url
            else:
                # Use GET request with manual redirect following to see each step
                response = session.get(redirect_url, allow_redirects=True, timeout=20, stream=True)
            
            # Get the final URL after all redirects
            final_url = response.url
            
            # Close the response to avoid downloading content
            response.close()
            session.close()
            
            # Check if we actually got redirected
            if final_url == redirect_url:
                print(f"  No redirect occurred: {redirect_url[:50]}...")
                return redirect_url
            elif 'adzuna.com' in final_url:
                print(f"  Stayed on Adzuna: {redirect_url[:40]}... -> {final_url[:60]}...")
                return final_url
            else:
                print(f"  Resolved: {redirect_url[:40]}... -> {final_url[:60]}...")
                return final_url
                
        except requests.exceptions.RequestException as e:
            print(f"  Failed to resolve URL {redirect_url[:40]}...: {str(e)[:40]}...")
            return redirect_url
        except Exception as e:
            print(f"  Error resolving URL {redirect_url[:40]}...: {str(e)[:40]}...")
            return redirect_url
    
    def _resolve_job_urls(self, jobs: List[Dict], scrape_descriptions: bool = True) -> List[Dict]:
        """
        Resolve redirect URLs for a list of jobs and scrape full descriptions using browser.
        
        Args:
            jobs: List of job dictionaries
            scrape_descriptions: Whether to scrape full job descriptions from resolved URLs
            
        Returns:
            List of jobs with resolved URLs and scraped descriptions
        """
        if not jobs:
            return jobs
        
        print(f"Resolving URLs and scraping descriptions for {len(jobs)} jobs using browser...")
        
        # Initialize browser once for all jobs
        if scrape_descriptions:
            self._init_browser()
        
        try:
            for i, job in enumerate(jobs):
                redirect_url = job.get('url', '')
                if redirect_url:
                    print(f"  Job {i+1}/{len(jobs)}: {job.get('job_title', 'Unknown')[:40]}...")
                    
                    if scrape_descriptions:
                        # Use browser to resolve URL and scrape content in one step
                        final_url, scraped_content = self._resolve_url_with_browser(redirect_url)
                        job['url'] = final_url
                        
                        # Save scraped content if we got any
                        if scraped_content:
                            scrape_uid = self._save_scraped_content(scraped_content, final_url)
                            job['scrape_uid'] = scrape_uid
                            if scrape_uid:
                                print(f"    Saved {len(scraped_content)} chars -> folder: {scrape_uid}")
                            else:
                                print(f"    Failed to save scraped content")
                        else:
                            job['scrape_uid'] = ''
                            print(f"    No content scraped from this page")
                    else:
                        # Just resolve URL without scraping
                        resolved_url = self._resolve_url(redirect_url)
                        job['url'] = resolved_url
                        job['scrape_uid'] = ''
                    
                    # Rate limiting - be respectful with browser automation
                    time.sleep(2)  # Longer delay for browser operations
                else:
                    job['scrape_uid'] = ''
        
        finally:
            # Always close browser when done
            if scrape_descriptions:
                self._close_browser()
        
        print("URL resolution and description scraping completed.")
        return jobs
    
    def _resolve_job_urls_with_open_browser(self, jobs: List[Dict], scrape_descriptions: bool = True) -> List[Dict]:
        """
        Process jobs with an already-open browser (for per-page processing).
        
        Args:
            jobs: List of job dictionaries
            scrape_descriptions: Whether to scrape descriptions
            
        Returns:
            List of jobs with resolved URLs and scraped descriptions
        """
        if not jobs:
            return jobs
        
        # Browser should already be initialized
        if not self.driver:
            print("Warning: Browser not initialized for per-page processing")
            return jobs
        
        for i, job in enumerate(jobs):
            redirect_url = job.get('url', '')
            if redirect_url:
                print(f"    Job {i+1}/{len(jobs)}: {job.get('job_title', 'Unknown')[:50]}...")
                
                if scrape_descriptions:
                    # Verify browser is still working before processing
                    if not self.driver:
                        print(f"      CRITICAL: Browser not available - attempting to restart...")
                        self._init_browser()
                        if not self.driver:
                            raise Exception("Cannot restart browser - stopping processing to prevent data loss")
                    # Use browser to resolve URL and scrape content
                    final_url, scraped_content = self._resolve_url_with_browser(redirect_url)
                    job['url'] = final_url
                    
                    # Save scraped content if we got any
                    if scraped_content:
                        scrape_uid = self._save_scraped_content(scraped_content, final_url)
                        job['scrape_uid'] = scrape_uid
                        if scrape_uid:
                            print(f"      Saved {len(scraped_content)} chars -> folder: {scrape_uid}")
                    else:
                        job['scrape_uid'] = ''
                        print(f"      No content scraped")
                else:
                    job['scrape_uid'] = ''
                
                # Run LLM enrichment on this individual job immediately
                try:
                    print(f"      Running LLM enrichment...")
                    job_for_llm = [job]  # LLM function expects a list
                    from llm_enricher import enrich_fields
                    import pandas as pd
                    
                    df = pd.DataFrame(job_for_llm)
                    enriched_df = enrich_fields(df)
                    enriched_job = enriched_df.iloc[0].to_dict()
                    
                    # Update the job with LLM results
                    job.update(enriched_job)
                    print(f"      LLM enrichment completed")
                    
                except Exception as e:
                    print(f"      LLM enrichment failed: {str(e)[:30]}...")
                    # Fill with defaults if LLM fails
                    job.update({
                        'benefits': 'NA',
                        'training_required': 'NA', 
                        'training_provided': 'NA',
                        'company_homepage': ''
                    })
                
                # Save this individual job to database immediately (with LLM data)
                try:
                    from storage import save_new_ids
                    save_new_ids([job], 'sqlite')
                    print(f"      Saved complete job to database: {job.get('listing_id', 'unknown')}")
                except Exception as e:
                    print(f"      Database save failed: {str(e)[:30]}...")
                
                # Shorter delay since browser is already warmed up
                time.sleep(1)
            else:
                job['scrape_uid'] = ''
        
        return jobs
    
    def _sync_database_to_csv(self, csv_filename: str):
        """
        Internal sync function to update CSV from database.
        
        Args:
            csv_filename: CSV file to sync to
        """
        import sqlite3
        import pandas as pd
        
        # Get all jobs from database with complete data
        with sqlite3.connect('job_listings.db') as conn:
            cursor = conn.execute("""
                SELECT listing_id, employer, job_title, job_description, pay, location,
                       benefits, training_required, training_provided, company_homepage,
                       url, date_posted, scrape_uid, date_processed
                FROM processed_jobs 
                ORDER BY date_processed DESC
            """)
            db_jobs = cursor.fetchall()
        
        if not db_jobs:
            return  # No jobs in database
        
        # Check what's already in CSV
        csv_jobs = set()
        if os.path.exists(csv_filename):
            try:
                existing_df = pd.read_csv(csv_filename)
                csv_jobs = set(existing_df['listing_id'].astype(str))
            except Exception:
                pass  # CSV might be corrupted or locked
        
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
            return  # CSV is up to date
        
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
        file_exists = os.path.exists(csv_filename)
        if file_exists:
            missing_df.to_csv(csv_filename, mode='a', header=False, index=False, encoding='utf-8-sig', quoting=1)
        else:
            missing_df.to_csv(csv_filename, index=False, encoding='utf-8-sig', quoting=1)
    
    def _append_jobs_to_csv(self, jobs: List[Dict], csv_filename: str):
        """
        Append jobs to CSV file with proper column ordering.
        
        Args:
            jobs: List of job dictionaries
            csv_filename: CSV file to append to
        """
        if not jobs:
            return
        
        import pandas as pd
        
        # Create DataFrame from jobs
        df = pd.DataFrame(jobs)
        
        # Remove raw_data column if it exists
        df = df.drop(columns=['raw_data'], errors='ignore')
        
        # Ensure columns are in the correct order
        correct_column_order = [
            'employer', 'job_title', 'job_description', 'pay', 'location',
            'benefits', 'training_required', 'training_provided', 'company_homepage',
            'listing_id', 'url', 'date_posted', 'scrape_uid'
        ]
        
        # Reorder columns to match (only include columns that exist)
        available_columns = [col for col in correct_column_order if col in df.columns]
        df = df[available_columns]
        
        # Check if file exists
        file_exists = os.path.exists(csv_filename)
        
        if file_exists:
            # Append without headers
            df.to_csv(csv_filename, mode='a', header=False, index=False, encoding='utf-8-sig', quoting=1)
        else:
            # Create new file with headers
            df.to_csv(csv_filename, index=False, encoding='utf-8-sig', quoting=1)
    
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
            'employer': self._clean_text(employer),
            'job_title': self._clean_text(job.get('title', '')),
            'job_description': self._clean_text(job.get('description', '')),
            'pay': self._clean_text(pay),
            'location': self._clean_text(job_location),
            'benefits': None,  # To be filled by LLM
            'training_required': None,  # To be filled by LLM
            'training_provided': None,  # To be filled by LLM
            'company_homepage': '',  # To be filled by LLM
            'listing_id': str(job.get('id', '')),
            'url': job.get('redirect_url', ''),
            'date_posted': job.get('created', ''),
            'scrape_uid': '',  # Will be filled during scraping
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
                return f'${min_val:,}-${max_val:,}{predicted_note}'
        elif min_val:
            return f'${min_val:,}+{predicted_note}'
        elif max_val:
            return f'Up to ${max_val:,}{predicted_note}'
        
        return 'Not specified'
    


def fetch_jobs(location: str, distance_miles: int, num_results: int, resolve_urls: bool = False, seen_ids: set = None, scrape_descriptions: bool = True, exclude_keywords: list = None) -> List[Dict]:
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
    return client.fetch_jobs(location, distance_miles, num_results, resolve_urls, seen_ids, scrape_descriptions, exclude_keywords)

