"""Read-only access to OneDrive for work or school, using your browser's cookies."""
import http.client
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

AUTH_COOKIES = ("FedAuth", "rtFa")  # the only cookies that are ever sent
RETRY_STATUS = (429, 500, 502, 503, 504)
NETWORK_ERRORS = (OSError, http.client.HTTPException)  # includes URLError and timeouts


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Never follow redirects, so cookies cannot be forwarded to another site."""

    def redirect_request(self, *args, **kwargs):
        return None


def quote_path(path):
    """A server path as an OData string parameter."""
    return urllib.parse.quote("'" + path.replace("'", "''") + "'", safe="")


class Session:
    def __init__(self, cookie_file):
        self.cookies = []  # (domain, name, value)
        try:
            with open(cookie_file, encoding="utf-8-sig") as f:
                for line in f:
                    line = line.rstrip("\r\n")
                    if line.startswith("#HttpOnly_"):
                        line = line[len("#HttpOnly_"):]
                    elif line.startswith("#"):
                        continue
                    parts = line.split("\t")
                    if len(parts) == 7 and parts[5] in AUTH_COOKIES:
                        domain = parts[0].lower()
                        if domain.lstrip(".").endswith("sharepoint.com"):
                            self.cookies.append((domain, parts[5], parts[6]))
        except FileNotFoundError:
            sys.exit(f"Cannot find {cookie_file}. See README.md for how to export your cookies.")
        hosts = sorted({d for d, n, _ in self.cookies
                        if n == "FedAuth" and d.endswith("-my.sharepoint.com")})
        if len(hosts) != 1:
            sys.exit("Expected sign-in cookies for exactly one OneDrive "
                     f"(something-my.sharepoint.com), but found {len(hosts)}. Open OneDrive in "
                     "your browser, then export cookies.txt again.")
        self.host = hosts[0]
        self._opener = urllib.request.build_opener(_NoRedirect)

    def _cookie_header(self, host):
        found = {}
        for domain, name, value in self.cookies:
            if host == domain or (domain.startswith(".") and host.endswith(domain)):
                found[name] = value
        return "; ".join(f"{name}={value}" for name, value in found.items())

    def open(self, url, headers=None):
        """One GET request. Only HTTPS addresses on sharepoint.com are allowed."""
        parts = urllib.parse.urlsplit(url)
        if parts.scheme != "https" or not parts.netloc.lower().endswith(".sharepoint.com"):
            raise ValueError(f"refusing to send cookies to {parts.netloc!r}")
        request = urllib.request.Request(url, headers={
            "Cookie": self._cookie_header(parts.netloc.lower()),
            "Accept": "application/json;odata=nometadata",
            **(headers or {}),
        })
        return self._opener.open(request, timeout=60)

    def get_json(self, url, attempts=6):
        for attempt in range(attempts):
            wait = min(2 ** attempt, 30)
            try:
                with self.open(url) as response:
                    return json.load(response)
            except urllib.error.HTTPError as e:
                if e.code not in RETRY_STATUS or attempt == attempts - 1:
                    raise
                retry_after = e.headers.get("Retry-After") or ""
                if retry_after.isdigit():
                    wait = int(retry_after)
            except NETWORK_ERRORS:
                if attempt == attempts - 1:
                    raise
            time.sleep(wait)

    def values(self, url):
        """All results from a paged SharePoint request."""
        while url:
            data = self.get_json(url)
            yield from data["value"]
            url = data.get("odata.nextLink")

    def api(self, site, call, path=None, host=None):
        """Address of a SharePoint REST call. `path` fills the @f parameter."""
        url = f"https://{host or self.host}{urllib.parse.quote(site)}/_api/{call}"
        if path is not None:
            url += ("&" if "?" in call else "?") + "@f=" + quote_path(path)
        return url

    def my_site(self):
        """Server path of your OneDrive, such as /personal/jdoe_school_edu."""
        url = self.api("", "SP.UserProfiles.PeopleManager/GetMyProperties?$select=PersonalUrl")
        try:
            personal = self.get_json(url).get("PersonalUrl")
        except urllib.error.HTTPError as e:
            if e.code in (401, 403):
                sys.exit("SharePoint rejected your cookies. Sign in to OneDrive again and "
                         "export a new cookies.txt.")
            raise
        if not personal:
            sys.exit("SharePoint did not report a OneDrive address for this account.")
        return urllib.parse.unquote(urllib.parse.urlsplit(personal).path).rstrip("/")
