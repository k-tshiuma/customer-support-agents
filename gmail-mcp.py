import os
import json
import re
from pathlib import Path
import google.generativeai as genai
from google.oauth2 import service_account
from googleapiclient.discovery import build
from dotenv import load_dotenv

# Load environment variables
load_dotenv('.env.automation')

# ==================================================================
# Phase 1: Email Retrieval & Initial Filtering
# ==================================================================

class EmailFilter:
    def __init__(self, config_path='blocked_config.json'):
        self.config_path = config_path
        self.blocked_domains = []
        self.blocked_addresses = []
        self.blocked_mailed_by = []
        self.load_config()

    # Loads the blocked configuration from the JSON file.
    def load_config(self):
        """Loads the blocked configuration from the JSON file."""
        if not os.path.exists(self.config_path):
            print(f"Warning: Configuration file {self.config_path} not found.")
            return

        try:
            with open(self.config_path, 'r') as f:
                config = json.load(f)
                self.blocked_domains = [
                    d.lower().strip()
                    for d in config.get('blocked_domains', [])
                ]
                self.blocked_addresses = [
                    a.lower().strip()
                    for a in config.get('blocked_addresses', [])
                ]
                self.blocked_mailed_by = [
                    m.lower().strip()
                    for m in config.get('blocked_mailed_by', [])
                ]
        except Exception as e:
            print(f"Error loading configuration: {e}")

    # Extracts email address from 'Name <email@domain.com>'.
    def _extract_email(self, address_string):
        """Extracts email address from 'Name <email@domain.com>'."""
        if not address_string:
            return ""
        match = re.search(r'<(.*)>', address_string)
        if match:
            return match.group(1).lower().strip()
        return address_string.lower().strip()

    # Extracts the domain from an email address.
    def _get_domain(self, email_address):
        """Extracts the domain from an email address."""
        if '@' in email_address:
            return email_address.split('@')[-1].lower().strip()
        return email_address.lower().strip()

    # Determines if an email should be ignored based on the rules.
    def should_ignore(self, email_data):
        """
        Determines if an email should be ignored based on the rules.
        Returns (bool, reason)
        """
        sender_full = email_data.get('sender', '')
        sender_email = self._extract_email(sender_full)
        sender_domain = self._get_domain(sender_email)

        reply_to = self._extract_email(email_data.get('reply_to', ''))
        return_path = self._extract_email(email_data.get('return_path', ''))
        mailed_by = email_data.get('mailed_by', '').lower().strip()

        # Check Blocked Addresses
        blocked_addrs = (sender_email in self.blocked_addresses or
                         reply_to in self.blocked_addresses or
                         return_path in self.blocked_addresses)
        if blocked_addrs:
            self._log_ignored(sender_email, "blocked_addresses")
            return True, "blocked_addresses"

        # Check Blocked Domains
        if sender_domain in self.blocked_domains:
            self._log_ignored(sender_email, "blocked_domains")
            return True, "blocked_domains"

        # Check Blocked Domains for Reply-To and Return-Path
        reply_domain = self._get_domain(reply_to)
        return_domain = self._get_domain(return_path)
        if (reply_domain in self.blocked_domains or
                return_domain in self.blocked_domains):
            self._log_ignored(sender_email, "blocked_domains")
            return True, "blocked_domains"

        # Check mailed-by headers
        return_path_domain = self._get_domain(return_path)
        if (mailed_by in self.blocked_mailed_by or
                return_path_domain in self.blocked_mailed_by):
            self._log_ignored(sender_email, "blocked_mailed_by")
            return True, "blocked_mailed_by"

        return False, None

    # Logs the ignored email details.
    def _log_ignored(self, sender, reason):
        """Logs the ignored email details."""
        print(f"\n[IGNORED EMAIL]\nSender: {sender}\nReason: {reason}\n")


class GmailSheetsHandler:
    def __init__(self):
        self.scopes = [
            'https://www.googleapis.com/auth/gmail.readonly',
            'https://www.googleapis.com/auth/spreadsheets'
        ]
        self.creds_file = os.getenv(
            'SERVICE_ACCOUNT_FILE',
            'service_account_credentials.json'
        )
        self.delegated_user = os.getenv(
            'DELEGATED_USER',
            'patrick@getsharedcontacts.com'
        )
        self.spreadsheet_id = os.getenv('SPREADSHEET_ID')
        self.sheet_name = os.getenv('SHEET_NAME', 'Support_Logs')

        self.creds = self._authenticate()
        self.gmail_service = build('gmail', 'v1', credentials=self.creds)
        self.sheets_service = build('sheets', 'v4', credentials=self.creds)

    # Authenticates using Service Account and Domain-Wide Delegation.
    def _authenticate(self):
        """Authenticates using Service Account and Domain-Wide Delegation."""
        if not os.path.exists(self.creds_file):
            raise FileNotFoundError(
                f"Credentials file {self.creds_file} not found. "
                f"Please follow the SERVICE_ACCOUNT_GUIDE.md"
            )

        creds = service_account.Credentials.from_service_account_file(
            self.creds_file, scopes=self.scopes
        )
        # Impersonate the user
        delegated_creds = creds.with_subject(self.delegated_user)
        return delegated_creds

    # Fetches the metadata and snippets for the last 'limit' emails.
    def get_recent_emails(self, limit=10):
        """Fetches the metadata and snippets for the last 'limit' emails."""
        try:
            results = self.gmail_service.users().messages().list(
                userId='me', maxResults=limit
            ).execute()

            messages = results.get('messages', [])
            email_data = []

            for msg in messages:
                m = self.gmail_service.users().messages().get(
                    userId='me', id=msg['id'], format='full'
                ).execute()

                payload = m['payload']
                headers = payload.get('headers', [])

                subject = next(
                    (h['value'] for h in headers
                     if h['name'].lower() == 'subject'),
                    'No Subject'
                )
                sender = next(
                    (h['value'] for h in headers
                     if h['name'].lower() == 'from'),
                    'Unknown'
                )
                date = next(
                    (h['value'] for h in headers
                     if h['name'].lower() == 'date'),
                    'Unknown'
                )
                cc = next(
                    (h['value'] for h in headers
                     if h['name'].lower() == 'cc'),
                    ''
                )

                # Additional headers for filtering
                reply_to = next(
                    (h['value'] for h in headers
                     if h['name'].lower() == 'reply-to'),
                    ''
                )
                return_path = next(
                    (h['value'] for h in headers
                     if h['name'].lower() == 'return-path'),
                    ''
                )

                # Gmail's 'mailed-by' is often the domain in
                # Authentication-Results or Return-Path
                # We'll try to extract it from Authentication-Results
                # if it contains 'smtp.mailfrom='
                auth_results = next(
                    (h['value'] for h in headers
                     if h['name'].lower() == 'authentication-results'),
                    ''
                )
                mailed_by = ''
                if 'smtp.mailfrom=' in auth_results:
                    try:
                        mailed_by = (
                            auth_results.split('smtp.mailfrom=')[1]
                            .split(';')[0]
                            .split(' ')[0]
                            .strip()
                        )
                    except IndexError:
                        pass

                snippet = m.get('snippet', '')

                email_data.append({
                    'id': msg['id'],
                    'sender': sender,
                    'cc': cc,
                    'reply_to': reply_to,
                    'return_path': return_path,
                    'mailed_by': mailed_by,
                    'subject': subject,
                    'date': date,
                    'snippet': snippet
                })

            return email_data
        except Exception as e:
            print(f"Error fetching emails: {e}")
            return []

    # ==================================================================
    # Phase 4: Logging & Reporting
    # ==================================================================

    # Fetches the list of Message IDs already present in the sheet.
    def get_logged_message_ids(self):
        """Fetches the list of Message IDs already present in the sheet."""
        if not self.spreadsheet_id:
            return set()
        try:
            # Assume Message ID is in column I (9th column)
            range_name = f"{self.sheet_name}!I2:I"
            result = self.sheets_service.spreadsheets().values().get(
                spreadsheetId=self.spreadsheet_id, range=range_name
            ).execute()
            values = result.get('values', [])
            return {row[0] for row in values if row}
        except Exception as e:
            print(f"Note: Could not fetch existing IDs (might be empty): {e}")
            return set()

    # Appends a row of data to the Google Sheet.
    def append_to_sheet(self, row_data):
        """Appends a row of data to the Google Sheet."""
        if not self.spreadsheet_id:
            print("Error: SPREADSHEET_ID not set in .env.automation")
            return

        try:
            # We expect 9 columns now:
            # Sender | CC | Subject | Date | Content | Analysis |
            # Solution | Response | Message ID
            range_name = f"{self.sheet_name}!A:I"
            body = {
                'values': [row_data]
            }
            self.sheets_service.spreadsheets().values().append(
                spreadsheetId=self.spreadsheet_id,
                range=range_name,
                valueInputOption='RAW',
                body=body
            ).execute()
            print(f"Successfully logged row to {self.sheet_name}")
        except Exception as e:
            print(f"Error appending to sheet: {e}")


# ==================================================================
# Phase 3: AI Analysis & Solution Generation
# ==================================================================

class KnowledgeBridge:
    def __init__(
        self,
        knowledge_path="C:/Users/tshik/.gemini/antigravity/knowledge"
    ):
        self.knowledge_path = Path(knowledge_path)
        self.knowledge_items = {}
        self.load_knowledge()

    # Crawls the knowledge directory and loads metadata and artifacts.
    def load_knowledge(self):
        """Crawls the knowledge directory and loads metadata and artifacts."""
        if not self.knowledge_path.exists():
            print(f"Warning: Knowledge path {self.knowledge_path} not found.")
            return

        for ki_dir in self.knowledge_path.iterdir():
            if ki_dir.is_dir():
                metadata_file = ki_dir / "metadata.json"
                if metadata_file.exists():
                    with open(metadata_file, "r") as f:
                        metadata = json.load(f)

                    artifacts_dir = ki_dir / "artifacts"
                    artifacts = {}
                    if artifacts_dir.exists():
                        for art_file in artifacts_dir.glob("**/*"):
                            if art_file.is_file():
                                try:
                                    with open(art_file, "r",
                                              encoding="utf-8") as f:
                                        artifacts[art_file.name] = f.read()
                                except Exception as e:
                                    print(f"Could not read artifact "
                                          f"{art_file}: {e}")

                    self.knowledge_items[ki_dir.name] = {
                        "metadata": metadata,
                        "artifacts": artifacts
                    }

    # Returns a concatenated string of all knowledge for LLM context.
    def get_all_context(self):
        """Returns a concatenated string of all knowledge for LLM context."""
        context = []
        for name, item in self.knowledge_items.items():
            context.append(
                f"### Knowledge Item: {item['metadata'].get('title', name)}"
            )
            context.append(f"Summary: {item['metadata'].get('summary', '')}")
            for art_name, content in item["artifacts"].items():
                context.append(f"#### Artifact: {art_name}")
                context.append(content)
                context.append("-" * 20)
        return "\n".join(context)

    # Simple keyword search (can be improved with embeddings later).
    def search_knowledge(self, query):
        """Simple keyword search (can be improved with embeddings later)."""
        # For now, we'll just return the relevant items if keywords match
        results = []
        query_words = query.lower().split()
        for name, item in self.knowledge_items.items():
            content_to_search = (
                f"{item['metadata'].get('title', '')} "
                f"{item['metadata'].get('summary', '')}"
            ).lower()
            if any(word in content_to_search for word in query_words):
                results.append(item)
        return results


class EmailAnalysisAgent:
    def __init__(self):
        self.api_key = os.getenv('GEMINI_API_KEY')
        if not self.api_key:
            raise ValueError("GEMINI_API_KEY not found in .env.automation")

        genai.configure(api_key=self.api_key)
        self.model = genai.GenerativeModel('gemini-flash-latest')
        self.kb = KnowledgeBridge()

    # Analyzes an email using the knowledge base and Gemini.
    def analyze_email(self, email_data):
        """Analyzes an email using the knowledge base and Gemini."""
        kb_context = self.kb.get_all_context()

        prompt = f"""
You are the "Shared Contacts for Gmail" Support Assistant.
Your goal is to analyze customer emails and provide structured support data.

### GLOBAL KNOWLEDGE BASE CONTEXT:
{kb_context}

### EMAIL TO ANALYZE:
Sender: {email_data['sender']}
Subject: {email_data['subject']}
Date: {email_data['date']}
Snippet: {email_data['snippet']}

### INSTRUCTIONS:
1. Determine if this email is related to "ContactsFlow" or
   "Shared Contacts for Gmail" support (Technical or Billing).
2. If it is NOT related, mark it as "Unrelated".
3. If it IS related, provide:
   - **Classification**: [Technical / Billing / Feature Request]
   - **Analysis**: A concise summary of the customer's core issue,
     incorporating all context from the snippet.
   - **Solution**: A definitive, single step-by-step resolution based
     on the knowledge base.
   - **Suggested Response**: A single, polite, and complete email draft.
     DO NOT provide multiple options.

### OUTPUT FORMAT (JSON):
{{
    "is_relevant": true/false,
    "classification": "...",
    "analysis": "...",
    "solution": "...",
    "suggested_response": "..."
}}
"""
        try:
            response = self.model.generate_content(prompt)
            # Basic parsing of JSON response
            return response.text
        except Exception as e:
            print(f"AI Analysis Error: {e}")
            return None


# ==================================================================
# Phase 2: Relevance Check & Categorization (Main Automation Cycle)
# ==================================================================

# Main function to orchestrate the email support automation cycle.
def main():
    print("--- Starting Email Support Automation Agent ---")

    try:
        handler = GmailSheetsHandler()
        agent = EmailAnalysisAgent()
        email_filter = EmailFilter()
    except Exception as e:
        print(f"Initialization Failed: {e}")
        return

    print("Fetching recent emails...")
    emails = handler.get_recent_emails(limit=10)

    if not emails:
        print("No emails found.")
        return

    # 1. Fetch already processed IDs from the sheet
    processed_ids = handler.get_logged_message_ids()

    # 2. Group by normalized subject (Case-level grouping)
    unique_cases = {}
    for email in emails:
        if email['id'] in processed_ids:
            continue

        # Normalize subject (remove Re:/Fwd: prefix)
        clean_subject = (
            email['subject'].lower()
            .replace('re:', '')
            .replace('fwd:', '')
            .strip()
        )

        # Keep only the latest email for each thread subject
        if clean_subject not in unique_cases:
            unique_cases[clean_subject] = email

    print(f"Processing {len(unique_cases)} new unique cases "
          f"(Filtered from {len(emails)} emails).")

    for email in unique_cases.values():
        # Check if email should be ignored
        ignored, reason = email_filter.should_ignore(email)
        if ignored:
            # We don't process this email at all
            continue

        print(f"Analyzing: {email['subject']} from {email['sender']}")

        raw_analysis = agent.analyze_email(email)
        if not raw_analysis:
            continue

        clean_json = (
            raw_analysis.replace('```json', '')
            .replace('```', '')
            .strip()
        )

        try:
            analysis_data = json.loads(clean_json)

            if not analysis_data.get('is_relevant', False):
                print("Skipping unrelated email.")
                continue

            # Prepare row for Google Sheets (9 columns):
            row = [
                email['sender'],
                email['cc'],
                email['subject'],
                email['date'],
                email['snippet'],
                analysis_data.get('analysis', ''),
                analysis_data.get('solution', ''),
                analysis_data.get('suggested_response', ''),
                email['id']  # Column I: Message ID
            ]

            handler.append_to_sheet(row)
            print(f"Logged: {email['subject']}")

        except json.JSONDecodeError:
            print(f"Error parsing AI response for: {email['subject']}")

    print("--- Automation Cycle Complete ---")
