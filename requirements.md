# Adzuna Job Intelligence – Requirements Document

## Project Overview
We are building a Python-based data pipeline to:
1. Retrieve the latest job listings from the **Adzuna API** within a given location and radius.  
2. Extract structured job data (employer, title, pay, benefits, training, etc.).  
3. Use a **language model (LLM)** to infer missing fields when the Adzuna API doesn’t provide them,  
   filling them only when confidence is high.  
4. Output unique, clean, repeatable datasets (no duplicate listings across runs).  

This system will be used to identify and analyze local job opportunities for downstream marketing and workforce development work.

---

## Functional Requirements

### 1. Data Retrieval
- Use the **Adzuna API** (U.S. endpoint) to fetch recent job postings.
- Inputs:
  - `location` (e.g., "Portland, Oregon")
  - `distance_miles` (numeric)
  - `num_results` (number of listings desired)
- Query example:
  ```
  GET https://api.adzuna.com/v1/api/jobs/us/search/{page}?app_id={APP_ID}&app_key={APP_KEY}&where={location}&distance={distance_miles}&results_per_page=50&sort_by=date
  ```
- Fields retrieved:
  - `title`
  - `company.display_name`
  - `location.display_name`
  - `salary_min`, `salary_max`, `salary_is_predicted`
  - `description`
  - `redirect_url`
  - `created`
  - `id`

---

### 2. Data Normalization
All listings will be normalized into a consistent schema:

| Column | Description |
|---------|--------------|
| employer | `company.display_name` |
| job_title | `title` |
| job_description | `description` |
| pay | combined from `salary_min` and `salary_max` |
| benefits | extracted directly or inferred via LLM |
| training_required | inferred via LLM |
| training_provided | inferred via LLM |
| listing_id | Adzuna `id` (or another unique ID employers would recognize) |
| url | `redirect_url` |
| date_posted | `created` |

---

### 3. LLM Enrichment Layer
If Adzuna’s API does not include a given field, the LLM will infer missing values from the job description.

**Prompt Template:**
```
You are extracting structured job data.

Given the description below, return JSON with:
- benefits
- training_required
- training_provided

Only fill a field if you are at least 80% confident in your inference.
Otherwise, return "NA".

Job Description:
{description}
```

**Expected Output:**
```json
{
  "benefits": "Health, dental, 401k",
  "training_required": "Medical certification",
  "training_provided": "Onboarding program"
}
```

LLM responses are parsed and merged into the final dataset.

---

### 4. Deduplication
- Maintain a local record (`sqlite` or JSONL file) of previously seen Adzuna IDs.
- Before outputting, filter out any previously processed listings.
- Each run returns **unique new listings** only.

---

### 5. Output Format
Final results exported as `adzuna_results.csv` or `adzuna_results.json`.

**Example Row:**

| employer | job_title | pay | benefits | training_required | training_provided | listing_id | url |
|-----------|------------|------|-----------|--------------------|-------------------|-------------|-----|
| Providence Health | Medical Assistant | $45k–$55k | Health, Dental | Medical cert | NA | adz123456 | https://adzuna.com/... |

---

## Non-Functional Requirements
- **Language:** Python 3.11+
- **Reliability:** Must gracefully handle missing fields and rate-limiting.
- **LLM Confidence:** Only infer fields if the model returns structured JSON with clear signal.
- **Performance:** Support up to 1,000 listings per batch run.
- **Persistence:** Keep a lightweight local record of processed listing IDs to ensure uniqueness.
- **Extensibility:** Easy to add new fields or change inference logic.

---

## 6. Directory Structure
```
adzuna-job-intel/
 ┣ src/
 ┃ ┣ main.py                # Entry point
 ┃ ┣ adzuna_client.py       # Handles API calls and pagination
 ┃ ┣ llm_enricher.py        # Calls LLM and parses inferred data
 ┃ ┣ storage.py             # Deduplication and local state
 ┣ .env                     # Contains APP_ID, APP_KEY, OPENAI_API_KEY
 ┣ requirements.txt
 ┣ README.md
 ┗ project_requirements.md  # This document
```

---

## 7. requirements.txt
```
requests
pandas
python-dotenv
openai
sqlalchemy
```

---

## 8. Example Main Flow
```python
# main.py
from src.adzuna_client import fetch_jobs
from src.llm_enricher import enrich_fields
from src.storage import load_seen_ids, save_new_ids
import pandas as pd

LOCATION = "Portland, Oregon"
DISTANCE = 25
COUNT = 100

jobs = fetch_jobs(LOCATION, DISTANCE, COUNT)
seen = load_seen_ids()

new_jobs = [j for j in jobs if j["id"] not in seen]
df = pd.DataFrame(new_jobs)

df = enrich_fields(df)
save_new_ids(df["id"].tolist())

df.to_csv("adzuna_results.csv", index=False)
```

---

## 9. Future Enhancements
- Add geolocation mapping (lat/lon → zip code)
- Classify job categories by industry via LLM
- Add employer website scraping
- Automate daily incremental updates via cron or GitHub Actions
