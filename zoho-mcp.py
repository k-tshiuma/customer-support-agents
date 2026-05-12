import os
import sys
import json
import requests
import hmac
import hashlib
import base64
from urllib.parse import urlencode
from dotenv import load_dotenv, set_key

# ==========================================
# PHASE 1 & PHASE 5: ZOHO DESK INTEGRATION
# ==========================================

class ZohoDeskHandler:
    def __init__(self, env_path=None):
        if env_path is None:
            # Default to .env.zoho in the root directory
            base_dir = os.path.dirname(
                os.path.dirname(os.path.abspath(__file__))
            )
            env_path = os.path.join(base_dir, ".env.zoho")

        load_dotenv(env_path)
        self.client_id = os.getenv("ZOHO_CLIENT_ID")
        self.client_secret = os.getenv("ZOHO_CLIENT_SECRET")
        self.portal_name = os.getenv("ZOHO_PORTAL_NAME")
        self.refresh_token = os.getenv("ZOHO_REFRESH_TOKEN")
        self.org_id = os.getenv("ZOHO_ORG_ID")
        self.base_url = "https://desk.zoho.com/api/v1"
        self.auth_url = "https://accounts.zoho.com/oauth/v2/token"
        self._access_token = None

        # Load signature
        self.signature = ""
        sig_path = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "templates", "signature.txt"
        )
        if os.path.exists(sig_path):
            with open(sig_path, "r", encoding="utf-8") as f:
                self.signature = f.read()

    def _apply_signature(self, content):
        """Appends the signature to the content."""
        if self.signature:
            # Ensure there is a double newline before the signature
            separator = "\n\n--\n" if "\n" in content else "<br><br>--<br>"
            sig_processed = self.signature.replace(
                '\\n', '<br>' if '<br>' in content else '\\n'
            )
            return f"{content}{separator}{sig_processed}"
        return content

    def get_access_token(self):
        """Refreshes the access token using the refresh token."""
        if not self.refresh_token:
            raise Exception(
                "No refresh token found. Please run initialize_auth() first."
            )

        payload = {
            'refresh_token': self.refresh_token,
            'client_id': self.client_id,
            'client_secret': self.client_secret,
            'grant_type': 'refresh_token'
        }

        response = requests.post(self.auth_url, data=payload)
        data = response.json()

        if 'access_token' in data:
            self._access_token = data['access_token']
            return self._access_token
        else:
            raise Exception(f"Failed to refresh token: {data}")

    def exchange_code(self, code, redirect_uri="https://localhost:8080"):
        """Exchanges the grant token (code) for access and refresh tokens."""
        payload = {
            'code': code,
            'client_id': self.client_id,
            'client_secret': self.client_secret,
            'grant_type': 'authorization_code',
            'redirect_uri': redirect_uri
        }

        response = requests.post(self.auth_url, data=payload)
        data = response.json()

        if 'refresh_token' in data:
            print(f"Success! Refresh Token: {data['refresh_token']}")
            # We would typically save this to .env.zoho
            return data
        else:
            raise Exception(f"Failed to exchange code: {data}")

    def get_organizations(self):
        """Fetches the organizations to find the Org ID."""
        headers = {'Authorization': f'Bearer {self.get_access_token()}'}
        url = f"{self.base_url}/organizations"
        response = requests.get(url, headers=headers)
        return response.json()

    def list_tickets(self, status="Open", limit=10):
        """Lists tickets with the specified status."""
        headers = {
            'Authorization': f'Bearer {self.get_access_token()}',
            'orgId': self.org_id
        }
        params = {'status': status, 'limit': limit}
        url = f"{self.base_url}/tickets"
        response = requests.get(url, headers=headers, params=params)
        return response.json()

    # --- Phase 1: Data Retrieval Functions ---
    def get_ticket(self, ticket_id):
        """Phase 1: Fetches detailed information for a specific ticket."""
        headers = {
            'Authorization': f'Bearer {self.get_access_token()}',
            'orgId': self.org_id
        }
        url = f"{self.base_url}/tickets/{ticket_id}"
        response = requests.get(url, headers=headers)
        return response.json()

    def get_ticket_threads(self, ticket_id):
        """Phase 1: Fetches all conversation threads (messages) for a ticket."""
        headers = {
            'Authorization': f'Bearer {self.get_access_token()}',
            'orgId': self.org_id
        }
        url = f"{self.base_url}/tickets/{ticket_id}/threads"
        response = requests.get(url, headers=headers)
        return response.json()

    def get_thread_detail(self, ticket_id, thread_id):
        """Phase 1: Fetches the detailed content of a specific thread."""
        headers = {
            'Authorization': f'Bearer {self.get_access_token()}',
            'orgId': self.org_id
        }
        url = f"{self.base_url}/tickets/{ticket_id}/threads/{thread_id}"
        response = requests.get(url, headers=headers)
        return response.json()

    # --- Phase 5: Execution Functions ---
    def add_comment(self, ticket_id, content, is_public=True):
        """Phase 5: Adds a comment to a ticket."""
        headers = {
            'Authorization': f'Bearer {self.get_access_token()}',
            'orgId': self.org_id,
            'Content-Type': 'application/json'
        }
        data = {
            'content': self._apply_signature(content),
            'isPublic': is_public
        }
        url = f"{self.base_url}/tickets/{ticket_id}/comments"
        response = requests.post(url, headers=headers, json=data)
        return response.json()

    def update_ticket_status(self, ticket_id, status):
        """Phase 5: Updates the status of a ticket."""
        headers = {
            'Authorization': f'Bearer {self.get_access_token()}',
            'orgId': self.org_id,
            'Content-Type': 'application/json'
        }
        data = {
            'status': status
        }
        url = f"{self.base_url}/tickets/{ticket_id}"
        response = requests.patch(url, headers=headers, json=data)
        return response.json()

    # --- Other Functions ---
    def draft_reply(self, ticket_id, content):
        """Drafts (or sends) a reply to a ticket."""
        headers = {
            'Authorization': f'Bearer {self.get_access_token()}',
            'orgId': self.org_id,
            'Content-Type': 'application/json'
        }
        data = {
            'content': self._apply_signature(content)
        }
        # Note: /sendReply actually sends the email in Zoho Desk
        url = f"{self.base_url}/tickets/{ticket_id}/sendReply"
        response = requests.post(url, headers=headers, json=data)
        return response.json()

    def download_attachment(self, download_url, save_path):
        """Downloads an attachment from Zoho Desk."""
        headers = {
            'Authorization': f'Bearer {self.get_access_token()}',
            'orgId': self.org_id
        }
        response = requests.get(download_url, headers=headers, stream=True)
        if response.status_code == 200:
            with open(save_path, 'wb') as f:
                for chunk in response.iter_content(chunk_size=8192):
                    f.write(chunk)
            return True
        else:
            raise Exception(f"Failed to download attachment: {response.text}")


# ==========================================
# PHASE 2: TECHNICAL IMPERSONATION (GSC & CONTACTS)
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
# PHASE 3: AI ANALYSIS & HELPER FUNCTIONS
# ==========================================

def analyze_ticket(ticket_number):
    """Phase 3: Analyzes a specific ticket by retrieving details and threads."""
    handler = ZohoDeskHandler()

    # Step 1: Search for the ticket ID using the ticket number
    print(f"Searching for Ticket #{ticket_number}...")
    headers = {
        'Authorization': f'Bearer {handler.get_access_token()}',
        'orgId': handler.org_id
    }
    # Search API: GET /tickets/search?ticketNumber=33180
    url = f"{handler.base_url}/tickets/search?ticketNumber={ticket_number}"
    response = requests.get(url, headers=headers)
    results = response.json()

    if 'data' in results and len(results['data']) > 0:
        ticket = results['data'][0]
        ticket_id = ticket['id']
        print(f"Found Ticket ID: {ticket_id}")

        # Step 2: Get detailed info
        details = handler.get_ticket(ticket_id)

        # Step 3: Get threads
        threads = handler.get_ticket_threads(ticket_id)

        # Output results for Antigravity to analyze
        print("\n--- TICKET DETAILS ---")
        print(json.dumps(details, indent=2))
        print("\n--- CONVERSATION THREADS ---")
        print(json.dumps(threads, indent=2))
    else:
        print(f"No ticket found with number {ticket_number}. "
              f"Results: {results}")

# ==========================================
# UTILITY FUNCTIONS
# ==========================================

def setup():
    """Utility: Setup Zoho handler and fetch organization ID."""
    handler = ZohoDeskHandler()
    env_path = os.path.join(
        os.path.dirname(os.path.abspath(__file__)),
        ".env.zoho"
    )

    # Extract code from user input (some users paste the whole URL)
    raw_input = input("Enter the Grant Token (code): ")
    code = raw_input.split('&')[0]

    print(f"Exchanging code: {code}...")
    try:
        tokens = handler.exchange_code(code)
        refresh_token = tokens['refresh_token']

        # Update .env.zoho with the refresh token
        set_key(env_path, "ZOHO_REFRESH_TOKEN", refresh_token)
        print("Refresh token saved.")

        # Reload handler to use the new token
        handler.refresh_token = refresh_token

        print("Fetching Organization ID...")
        orgs = handler.get_organizations()
        if 'data' in orgs and len(orgs['data']) > 0:
            org_id = orgs['data'][0]['id']
            set_key(env_path, "ZOHO_ORG_ID", org_id)
            print(f"Organization ID {org_id} saved.")
        else:
            print(f"Could not find Organization ID. API Response: {orgs}")

        print("\nSetup Complete! You can now use zoho_handler.py "
              "to manage tickets.")

    except Exception as e:
        print(f"Error during setup: {e}")

def fetch_and_save_org():
    """Utility: Fetch and save organization ID for Zoho Desk."""
    base_dir = os.path.dirname(os.path.abspath(__file__))
    env_path = os.path.join(base_dir, ".env.zoho")

    handler = ZohoDeskHandler()
    print("Fetching Organization ID...")
    try:
        orgs = handler.get_organizations()
        if 'data' in orgs and len(orgs['data']) > 0:
            # We take the first organization found
            org_id = str(orgs['data'][0]['id'])
            set_key(env_path, "ZOHO_ORG_ID", org_id)
            print(f"Success! Organization ID {org_id} saved to {env_path}")

            # Now let's test listing tickets
            handler.org_id = org_id
            print("\nTesting Ticket Listing...")
            tickets = handler.list_tickets()
            if 'data' in tickets:
                count = len(tickets['data'])
                print(f"Found {count} open tickets.")
                for ticket in tickets['data'][:3]:
                    print(f"- [{ticket['ticketNumber']}] {ticket['subject']}")
            else:
                print(f"Could not list tickets. Response: {tickets}")
        else:
            print(f"No organizations found. API Response: {orgs}")
    except Exception as e:
        print(f"Error: {e}")

def debug_exchange():
    """Utility: Debug the exchange of the grant token."""
    base_dir = os.path.dirname(os.path.abspath(__file__))
    env_path = os.path.join(base_dir, ".env.zoho")
    load_dotenv(env_path)
    client_id = os.getenv("ZOHO_CLIENT_ID")
    client_secret = os.getenv("ZOHO_CLIENT_SECRET")

    # Fresh code provided by user
    code = (
        "1000.9e79e12f58f952f5b353af496580ac0c."
        "1843dd24b10ab68323ec22ec8d77e1ce"
    )

    auth_url = "https://accounts.zoho.com/oauth/v2/token"

    payload = {
        'code': code,
        'client_id': client_id,
        'client_secret': client_secret,
        'grant_type': 'authorization_code',
        'redirect_uri': 'https://localhost:8080'
    }

    print(f"Sending request to {auth_url}...")
    print(f"Client ID: {client_id}")
    # print(f"Client Secret: {client_secret[:4]}...")

    response = requests.post(auth_url, data=payload)

    print(f"Status Code: {response.status_code}")
    print(f"Response Headers: {response.headers}")
    print(f"Response Body: {response.text}")
