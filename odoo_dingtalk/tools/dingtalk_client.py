# -*- coding: utf-8 -*-
import logging
import threading
import time

import requests

_logger = logging.getLogger(__name__)

# New style server API gateway (header authentication)
API_BASE_URL = "https://api.dingtalk.com"
# Old style server API gateway (query string authentication)
OAPI_BASE_URL = "https://oapi.dingtalk.com"
# Application access token, new style endpoint
ACCESS_TOKEN_PATH = "/v1.0/oauth2/accessToken"

# errcode returned by DingTalk when the token is invalid or expired: drop it and retry once
TOKEN_ERROR_CODES = frozenset({40014, 42001, 33012, 33013, 88})
# errcode worth a retry: system busy / rate limited
TRANSIENT_ERROR_CODES = frozenset({-1, 90002, 90006, 90018})

# Human readable hints, appended to the exception message
ERROR_HINTS = {
    -1: "the DingTalk service is busy, retry later",
    88: "the access token is invalid or expired, check the AppKey / AppSecret",
    40014: "the access token is invalid or expired, check the AppKey / AppSecret",
    42001: "the access token is invalid or expired, check the AppKey / AppSecret",
    33012: "the access token is invalid or expired, check the AppKey / AppSecret",
    33013: "the access token is invalid or expired, check the AppKey / AppSecret",
    400002: "invalid parameter, check the values sent to DingTalk",
    40035: "invalid parameter, check the department id / cursor / size / language",
    50004: "the department is out of the address book scope of this application",
    60003: "department not found, check the department id",
    60019: "no user could be read from this department",
    90018: "the API rate limit is reached, retry later",
}

# Same hints for the string codes returned by the new gateway
STRING_ERROR_HINTS = {
    "InvalidAuthentication": "check the AppKey / AppSecret",
    "invalidAuthentication": "check the AppKey / AppSecret",
    "invalidClientIdOrSecret": "check the AppKey / AppSecret of the application configuration",
    "Forbidden.AccessDenied.AccessTokenPermissionDenied":
        "the application lacks the permission required by this API, grant it in the developer console",
    "Forbidden.AccessDenied.IpNotInWhiteList":
        "the server IP is not in the whitelist of the application",
}


class DingTalkAPIError(Exception):
    """Error raised by the DingTalk client, carrying the DingTalk errcode."""

    def __init__(self, errcode, errmsg, api_path=None, request_id=None):
        self.errcode = errcode
        self.errmsg = errmsg
        self.api_path = api_path
        self.request_id = request_id
        message = "DingTalk API error [code %s] %s" % (errcode, errmsg)
        if api_path:
            message += " (%s)" % api_path
        hint = ERROR_HINTS.get(errcode) or STRING_ERROR_HINTS.get(str(errcode))
        if hint:
            message += " - %s" % hint
        if request_id:
            message += " [request id %s]" % request_id
        super().__init__(message)


class DingTalkClient:
    """DingTalk client, caching the application access token in memory.

    Every call is sent to the legacy gateway (``oapi.dingtalk.com``, token in the
    query string) or to the new gateway (``api.dingtalk.com``, token in the
    ``x-acs-dingtalk-access-token`` header), depending on the ``base`` argument.
    """

    MAX_ATTEMPTS = 3
    RETRY_DELAY = 1.0          # seconds, doubled on every attempt
    REQUEST_INTERVAL = 0.05    # minimum delay between two calls, keeps us far from the rate limit

    def __init__(self, app_key, app_secret, timeout=15):
        """Initialize the client.

        :param app_key: AppKey (Client ID) of the DingTalk application
        :param app_secret: AppSecret (Client Secret) of the DingTalk application
        """
        if not app_key or not app_secret:
            raise ValueError("App Key and App Secret are required.")
        self.app_key = app_key
        self.app_secret = app_secret
        self.timeout = timeout
        self._access_token = None
        self._expires_at = 0
        self._token_lock = threading.Lock()
        self._call_lock = threading.Lock()
        self._last_call_at = 0

    # ------------------------------------------------------------------
    # Token
    # ------------------------------------------------------------------
    def _fetch_access_token(self):
        self._access_token = None
        self._expires_at = 0
        try:
            response = requests.post(
                API_BASE_URL + ACCESS_TOKEN_PATH,
                json={"appKey": self.app_key, "appSecret": self.app_secret},
                timeout=self.timeout,
            )
        except requests.exceptions.RequestException as exc:
            raise DingTalkAPIError(-100, "Token request failed: %s" % exc, ACCESS_TOKEN_PATH) from exc

        try:
            result = response.json()
        except ValueError as exc:
            raise DingTalkAPIError(
                -102, "Token endpoint returned HTTP %s with a non JSON body" % response.status_code,
                ACCESS_TOKEN_PATH,
            ) from exc

        request_id = result.get("requestid") or result.get("requestId")
        token = result.get("accessToken")
        if not token:
            # the gateway answers 400 with a JSON body carrying code / message,
            # keep them instead of the bare HTTP error
            raise DingTalkAPIError(
                result.get("code") or response.status_code,
                result.get("message") or "no accessToken in the response (HTTP %s)" % response.status_code,
                ACCESS_TOKEN_PATH,
                request_id,
            )
        self._access_token = token
        # Expire 60 seconds early, so a nearly expired token is never reused
        self._expires_at = time.time() + int(result.get("expireIn") or 7200) - 60
        return self._access_token

    def get_access_token(self):
        """Return a valid access token, refreshed automatically when it is about to expire."""
        with self._token_lock:
            if self._access_token and time.time() < self._expires_at:
                return self._access_token
            return self._fetch_access_token()

    def invalidate_token(self):
        """Drop the cached token, the next call fetches a fresh one."""
        with self._token_lock:
            self._access_token = None
            self._expires_at = 0

    # ------------------------------------------------------------------
    # Throttling / transport
    # ------------------------------------------------------------------
    def _throttle(self):
        if self.REQUEST_INTERVAL <= 0:
            return
        with self._call_lock:
            wait = self.REQUEST_INTERVAL - (time.time() - self._last_call_at)
            if wait > 0:
                time.sleep(wait)
            self._last_call_at = time.time()

    def _request(self, method, api_path, base="oapi", params=None, json_data=None):
        """Send one HTTP request and return the decoded JSON body.

        :param base: ``oapi`` for the legacy gateway, ``api`` for the new one
        :raises DingTalkAPIError: on transport failures, HTTP errors or DingTalk errors
        """
        self._throttle()
        token = self.get_access_token()
        if base == "api":
            url = API_BASE_URL + api_path
            headers = {"x-acs-dingtalk-access-token": token, "Content-Type": "application/json"}
            query = dict(params or {})
        else:
            url = OAPI_BASE_URL + api_path
            headers = {"Content-Type": "application/json"}
            query = dict(params or {})
            query["access_token"] = token
        try:
            response = requests.request(
                method=method.upper(),
                url=url,
                params=query or None,
                json=json_data,
                headers=headers,
                timeout=self.timeout,
            )
        except requests.exceptions.RequestException as exc:
            _logger.error("DingTalk API network error (%s %s): %s", method, api_path, exc)
            raise DingTalkAPIError(-100, "Request failed: %s" % exc, api_path) from exc

        try:
            body = response.json()
        except ValueError as exc:
            raise DingTalkAPIError(-102, "Unable to decode the JSON response (HTTP %s)" % response.status_code,
                                   api_path) from exc

        if base == "api":
            if response.status_code >= 400:
                code = body.get("code") or response.status_code
                message = body.get("message") or response.reason
                raise DingTalkAPIError(code, message, api_path, body.get("requestid") or body.get("requestId"))
            return body

        errcode = body.get("errcode")
        if errcode is None:
            # some legacy endpoints answer with the payload only
            return body
        if int(errcode) != 0:
            raise DingTalkAPIError(int(errcode), body.get("errmsg") or "unknown error",
                                   api_path, body.get("request_id"))
        return body

    def call(self, method, api_path, base="oapi", params=None, json_data=None):
        """Request with retries: transient errors are retried, expired tokens refreshed once."""
        attempt = 1
        token_refreshed = False
        while True:
            try:
                return self._request(method, api_path, base=base, params=params, json_data=json_data)
            except DingTalkAPIError as exc:
                code = exc.errcode
                if code in TOKEN_ERROR_CODES and not token_refreshed:
                    _logger.info("DingTalk token rejected (%s), fetching a new one", code)
                    self.invalidate_token()
                    token_refreshed = True
                    continue
                if code in TRANSIENT_ERROR_CODES and attempt < self.MAX_ATTEMPTS:
                    delay = self.RETRY_DELAY * (2 ** (attempt - 1))
                    _logger.warning("DingTalk API %s failed with %s, retrying in %ss", api_path, code, delay)
                    time.sleep(delay)
                    attempt += 1
                    continue
                raise
