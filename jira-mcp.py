import os
import sys
import json
import requests
from requests.auth import HTTPBasicAuth
import hmac
import hashlib
import base64
from urllib.parse import urlencode
from dotenv import load_dotenv

# ==========================================
# PHASE 1 & PHASE 4: JIRA INTEGRATION
# ==========================================

class JiraHandler:
    def __init__(self, env_path=None):
        if env_path is None:
            # Default to .env.jira in the root directory
            base_dir = os.path.dirname(
                os.path.dirname(os.path.abspath(__file__))
            )
            env_path = os.path.join(base_dir, ".env.jira")

        load_dotenv(env_path)
        self.jira_url = os.getenv("JIRA_URL")
        self.email = os.getenv("JIRA_EMAIL")
        self.api_token = os.getenv("JIRA_TOKEN")
        self.project_key = os.getenv("JIRA_PROJECT_KEY")

        if not all([self.jira_url, self.email, self.api_token,
                    self.project_key]):
            # Fallback to main .env if .env.jira doesn't have all keys
            load_dotenv()
            self.jira_url = self.jira_url or os.getenv("JIRA_URL")
            self.email = self.email or os.getenv("JIRA_EMAIL")
            self.api_token = self.api_token or os.getenv("JIRA_TOKEN")
            self.project_key = (
                self.project_key or os.getenv("JIRA_PROJECT_KEY")
            )

        self.auth = HTTPBasicAuth(self.email, self.api_token)
        self.headers = {
            "Accept": "application/json",
            "Content-Type": "application/json"
        }

    # --- Phase 1: Data Retrieval Functions ---
    def list_recent_issues(self, limit=10):
        """Phase 1: Lists recent issues in the specified project using JQL."""
        endpoint = f"{self.jira_url}/rest/api/3/search/jql"
        jql = f"project = '{self.project_key}' ORDER BY created DESC"
        params = {
            "jql": jql,
            "maxResults": limit,
            "fields": ["summary", "status", "created", "assignee", "priority"]
        }

        response = requests.get(
            endpoint,
            headers=self.headers,
            auth=self.auth,
            params=params
        )
        return response.json()

    def get_issue(self, issue_key):
        """Phase 1: Fetches detailed information for a specific Jira issue."""
        endpoint = f"{self.jira_url}/rest/api/3/issue/{issue_key}"
        response = requests.get(endpoint, headers=self.headers, auth=self.auth)
        return response.json()

    def get_comments(self, issue_key):
        """Phase 1: Fetches all comments for a specific issue."""
        endpoint = f"{self.jira_url}/rest/api/3/issue/{issue_key}/comment"
        response = requests.get(endpoint, headers=self.headers, auth=self.auth)
        return response.json()

    # --- Phase 4: Execution Functions ---
    def add_comment(self, issue_key, text_content):
        """Phase 4: Adds a comment to an issue using Atlassian Document Format (ADF)."""
        endpoint = f"{self.jira_url}/rest/api/3/issue/{issue_key}/comment"

        # Construct ADF payload
        payload = {
            "body": {
                "version": 1,
                "type": "doc",
                "content": [
                    {
                        "type": "paragraph",
                        "content": [
                            {
                                "type": "text",
                                "text": text_content
                            }
                        ]
                    }
                ]
            }
        }

        response = requests.post(
            endpoint,
            headers=self.headers,
            auth=self.auth,
            json=payload
        )
        return response.json()

    def update_issue_status(self, issue_key, transition_id):
        """Phase 4: Updates the status of an issue via a transition."""
        endpoint = f"{self.jira_url}/rest/api/3/issue/{issue_key}/transitions"
        payload = {"transition": {"id": transition_id}}

        response = requests.post(
            endpoint,
            headers=self.headers,
            auth=self.auth,
            json=payload
        )
        return response.status_code


# ==========================================
# PHASE 2: CROSS-PLATFORM CONTEXT (GSC & CONTACTS)
# ==========================================

class GSCHandler:
    def __init__(self, env_path=None):
        if env_path is None:
            base_dir = os.path.dirname(os.path.abspath(__file__))
            env_path = os.path.join(os.path.dirname(base_dir), ".env.gsc")

        load_dotenv(env_path)
        self.api_key = os.getenv("GSC_API_KEY")
        self.account_id = os.getenv("GSC_ACCOUNT_ID")
        self.app_name = os.getenv("GSC_APPLICATION_NAME")
        self.base_url = os.getenv(
            "GSC_BASE_URL",
            "https://app.getsharedcontacts.com/public-api"
        )
        self.impersonation_header = os.getenv(
            "GSC_IMPERSONATION_HEADER",
            "x-impersonate-user"
        )

    def _generate_auth_token(self, method, url):
        """Generates the GSCAPP HMAC-SHA256 authorization token."""
        # The documentation says: Method + '\n' + URL
        message = f"{method.upper()}\n{url}"

        # HMAC-SHA256
        signature = hmac.new(
            self.api_key.encode('utf-8'),
            message.encode('utf-8'),
            hashlib.sha256
        ).digest()

        # Base64 encode the signature
        signature_b64 = base64.b64encode(signature).decode('utf-8')

        # Token format: GSCAPP ACCOUNT_ID.APPLICATION_NAME.HASH
        token = f"GSCAPP {self.account_id}.{self.app_name}.{signature_b64}"
        return token

    def _send_request(self, method, endpoint, data=None, params=None,
                      impersonate_user=None):
        """Sends an authenticated request to the GSC API."""
        url = f"{self.base_url}/{endpoint.lstrip('/')}"

        # If there are params, they are part of the URL for signature purposes
        # Note: GSC docs say 'complete URL'. In JS fetch(url), the url includes
        # params. We need to ensure the signature matches the exact URL called.
        request_url = url
        if params:
            query_string = urlencode(params)
            request_url = f"{url}?{query_string}"

        token = self._generate_auth_token(method, request_url)

        headers = {
            'Authorization': token,
            'Content-Type': 'application/json'
        }

        if impersonate_user:
            headers[self.impersonation_header] = impersonate_user

        print(f"Sending {method} to {request_url}...")

        if method.upper() == 'GET':
            response = requests.get(request_url, headers=headers)
        elif method.upper() == 'POST':
            response = requests.post(request_url, headers=headers, json=data)
        elif method.upper() == 'PUT':
            response = requests.put(request_url, headers=headers, json=data)
        elif method.upper() == 'PATCH':
            response = requests.patch(request_url, headers=headers, json=data)
        elif method.upper() == 'DELETE':
            response = requests.delete(request_url, headers=headers)
        else:
            raise ValueError(f"Unsupported method: {method}")

        return response

    def ping(self):
        """Tests connectivity to the GSC API."""
        return self._send_request('GET', 'ping')

    # --- Phase 2: Impersonation & Investigation Functions ---
    def list_contacts(self, impersonate_user=None, limit=100, page=1):
        """Phase 2: Lists contacts for a specific user via impersonation."""
        params = {'limit': limit, 'page': page}
        return self._send_request(
            'GET', 'contacts', params=params, impersonate_user=impersonate_user
        )

    def create_contact(self, impersonate_user, contact_data):
        """Phase 2: Creates a new contact for the specified user."""
        return self._send_request(
            'POST', 'contacts', data=contact_data,
            impersonate_user=impersonate_user
        )

    def update_contact(self, impersonate_user, contact_id, contact_data):
        """Phase 2: Updates an existing contact."""
        return self._send_request(
            'PUT', f'contacts/{contact_id}', data=contact_data,
            impersonate_user=impersonate_user
        )

    def delete_contact(self, impersonate_user, contact_id):
        """Phase 2: Deletes a contact."""
        return self._send_request(
            'DELETE', f'contacts/{contact_id}',
            impersonate_user=impersonate_user
        )

    def create_contact_in_list(self, contact_list_id, impersonate_user,
                               contact_data):
        """Phase 2: Creates a new contact within a specific contact list."""
        endpoint = f"contact-lists/{contact_list_id}/contacts"
        return self._send_request(
            'POST', endpoint, data=contact_data,
            impersonate_user=impersonate_user
        )

    def list_contact_lists(self, impersonate_user=None):
        """Phase 2: Lists all shared contact lists (labels)."""
        return self._send_request(
            'GET', 'contact-lists', impersonate_user=impersonate_user
        )


class ContactManagementService:
    def __init__(self, target_email):
        self.handler = GSCHandler()
        self.target_email = target_email

    def list_all_contacts(self):
        """Phase 2: Lists all contacts for the target client."""
        print(f"Fetching contacts for {self.target_email}...")
        response = self.handler.list_contacts(
            impersonate_user=self.target_email
        )
        return response.json()

    def list_contact_labels(self):
        """Phase 2: Lists all shared contact lists (labels) for the target client."""
        print(f"Fetching contact labels for {self.target_email}...")
        response = self.handler.list_contact_lists(
            impersonate_user=self.target_email
        )
        return response.json()

    def add_new_contact(self, given_name, family_name, email):
        """Phase 2: Adds a new contact to the target client's Google Contacts."""
        contact_data = {
            "givenName": given_name,
            "familyName": family_name,
            "emails": [{"type": "work", "address": email}]
        }
        print(f"Adding contact {given_name} {family_name} "
              f"to {self.target_email}...")
        response = self.handler.create_contact(
            impersonate_user=self.target_email,
            contact_data=contact_data
        )
        return response.json()

    def update_contact_email(self, contact_id, new_email):
        """Phase 2: Updates an existing contact's email."""
        contact_data = {
            "emails": [{"type": "work", "address": new_email}]
        }
        print(f"Updating contact {contact_id} for {self.target_email}...")
        response = self.handler.update_contact(
            impersonate_user=self.target_email,
            contact_id=contact_id,
            contact_data=contact_data
        )
        return response.json()

    def delete_contact(self, contact_id):
        """Phase 2: Deletes a contact from the target client's list."""
        print(f"Deleting contact {contact_id} from {self.target_email}...")
        response = self.handler.delete_contact(
            impersonate_user=self.target_email,
            contact_id=contact_id
        )
        return response.json()


# ==========================================
# UTILITY FUNCTIONS
# ==========================================

def verify_jira_connection():
    """Utility: Verify the connection to Jira and list recent issues."""
    print("Initializing Jira Handler...")
    handler = JiraHandler()

    print(f"Testing connection to {handler.jira_url} "
          f"for project {handler.project_key}...")
    try:
        issues = handler.list_recent_issues(limit=5)

        if 'issues' in issues:
            count = len(issues['issues'])
            print(f"Success! Found {count} recent issues in "
                  f"project {handler.project_key}.")
            for issue in issues['issues']:
                key = issue['key']
                status = issue['fields']['status']['name']
                summary = issue['fields']['summary']
                print(f"- [{key}] ({status}) {summary}")
        else:
            print(f"Could not list issues. API Response: "
                  f"{json.dumps(issues, indent=2)}")

    except Exception as e:
        print(f"Error connecting to Jira: {e}")
        print("\nNote: Please ensure you have created your .env.jira file "
              "with JIRA_URL, JIRA_EMAIL, JIRA_TOKEN, and JIRA_PROJECT_KEY.")
