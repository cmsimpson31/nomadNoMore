# Adzuna Job Intelligence System

A Python-based data pipeline that retrieves job listings from the Adzuna API, enriches them with AI-powered field inference, and outputs clean, deduplicated datasets for workforce development and market analysis.

## 🚀 Features

- **API Integration**: Fetches job listings from Adzuna's comprehensive job database
- **AI Enrichment**: Uses OpenAI's GPT models to infer missing job details (benefits, training requirements, etc.)
- **Smart Deduplication**: Maintains local storage to prevent duplicate job processing across runs
- **Flexible Output**: Supports both CSV and JSON export formats
- **Rate Limiting**: Respectful API usage with built-in rate limiting
- **Comprehensive Logging**: Detailed progress tracking and error handling

## 📋 Requirements

- Python 3.11+
- Adzuna API credentials (free at [developer.adzuna.com](https://developer.adzuna.com/))
- OpenAI API key (optional, for field enrichment)

## 🛠️ Installation

1. **Clone the repository:**
   ```bash
   git clone https://github.com/cmsimpson31/nomadNoMore.git
   cd nomadNoMore
   ```

2. **Install dependencies:**
   ```bash
   pip install -r requirements.txt
   ```

3. **Set up environment variables:**
   ```bash
   cp env.example .env
   ```
   
   Edit `.env` and add your API credentials:
   ```env
   ADZUNA_APP_ID=your_app_id_here
   ADZUNA_APP_KEY=your_app_key_here
   OPENAI_API_KEY=your_openai_api_key_here
   ```

## 🎯 Usage

### Basic Usage

Fetch 100 jobs from Portland, Oregon within 25 miles:

```bash
python src/main.py
```

### Advanced Usage

```bash
# Custom location and parameters
python src/main.py --location "Seattle, WA" --distance 50 --count 200

# Skip AI enrichment for faster processing
python src/main.py --no-llm --count 500

# Output as JSON instead of CSV
python src/main.py --format json --output jobs.json

# View processing statistics
python src/main.py --stats
```

### Command Line Options

| Option | Description | Default |
|--------|-------------|---------|
| `--location` | Search location | "Portland, Oregon" |
| `--distance` | Search radius in miles | 25 |
| `--count` | Number of jobs to fetch | 100 |
| `--output` | Output filename | "adzuna_results.csv" |
| `--format` | Output format (csv/json) | "csv" |
| `--no-llm` | Skip AI enrichment | False |
| `--storage` | Storage backend (sqlite/jsonl) | "sqlite" |
| `--stats` | Show statistics only | False |

## 📊 Output Schema

The system produces clean, structured job data with the following fields:

| Field | Description | Source |
|-------|-------------|--------|
| `employer` | Company name | Adzuna API |
| `job_title` | Job position title | Adzuna API |
| `job_description` | Full job description | Adzuna API |
| `pay` | Salary information | Adzuna API (formatted) |
| `location` | Job location | Adzuna API |
| `benefits` | Employee benefits | AI-inferred from description |
| `training_required` | Required training/certifications | AI-inferred from description |
| `training_provided` | Company-provided training | AI-inferred from description |
| `listing_id` | Unique job identifier | Adzuna API |
| `url` | Link to job posting | Adzuna API |
| `date_posted` | When job was posted | Adzuna API |

### Sample Output

```csv
employer,job_title,pay,benefits,training_required,training_provided,listing_id,url,date_posted
"Providence Health","Medical Assistant","$45,000–$55,000","Health, Dental, 401k","Medical certification","Onboarding program","adz123456","https://adzuna.com/...","2024-01-15T10:30:00Z"
```

## 🏗️ Architecture

```
src/
├── main.py              # Entry point and CLI interface
├── adzuna_client.py     # Adzuna API integration
├── llm_enricher.py      # OpenAI-powered field inference
└── storage.py           # Deduplication and persistence
```

### Key Components

- **AdzunaClient**: Handles API pagination, rate limiting, and data normalization
- **LLMEnricher**: Uses GPT models to infer missing job fields with confidence thresholds
- **JobStorage**: SQLite-based deduplication system with cleanup capabilities

## 🔧 Configuration

### Environment Variables

| Variable | Required | Description |
|----------|----------|-------------|
| `ADZUNA_APP_ID` | Yes | Your Adzuna API application ID |
| `ADZUNA_APP_KEY` | Yes | Your Adzuna API key |
| `OPENAI_API_KEY` | No | OpenAI API key (for field enrichment) |

### API Limits

- **Adzuna**: 1000 calls/month on free tier
- **OpenAI**: Pay-per-use (approximately $0.002 per job for enrichment)

## 📈 Performance

- **Processing Speed**: ~50-100 jobs/minute (with AI enrichment)
- **Memory Usage**: <100MB for typical workloads
- **Storage**: ~1KB per job in SQLite database

## 🔍 Monitoring

View processing statistics:

```bash
python src/main.py --stats
```

Output includes:
- Total jobs processed
- Recent activity (last 7 days)
- Top employers by job count
- Database health metrics

## 🚨 Error Handling

The system gracefully handles:
- API rate limits and timeouts
- Invalid or malformed job data
- Network connectivity issues
- LLM API failures (falls back to "NA" values)
- Database corruption (auto-recovery)

## 🔮 Future Enhancements

- [ ] Geolocation mapping (lat/lon → zip code)
- [ ] Industry classification via LLM
- [ ] Employer website scraping
- [ ] Automated daily updates via GitHub Actions
- [ ] Real-time job alerts
- [ ] Advanced analytics dashboard

## 🤝 Contributing

1. Fork the repository
2. Create a feature branch (`git checkout -b feature/amazing-feature`)
3. Commit your changes (`git commit -m 'Add amazing feature'`)
4. Push to the branch (`git push origin feature/amazing-feature`)
5. Open a Pull Request

## 📄 License

This project is licensed under the MIT License - see the [LICENSE](LICENSE) file for details.

## 🆘 Support

- **Issues**: [GitHub Issues](https://github.com/cmsimpson31/nomadNoMore/issues)
- **Documentation**: See `requirements.md` for detailed specifications
- **API Documentation**: [Adzuna API Docs](https://developer.adzuna.com/docs/search)
