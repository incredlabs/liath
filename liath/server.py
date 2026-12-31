"""
HTTP REST API server for Liath database.

This module provides a Flask-based HTTP server with endpoints for
authentication, namespace management, and query execution.

By default the server listens on 127.0.0.1 and every request must carry
``Authorization: Bearer <token>``. The token comes from ``--token`` or the
``LIATH_API_TOKEN`` environment variable; if neither is set a random token is
generated and printed at startup. ``--no-auth`` (or ``LIATH_NO_AUTH=1``)
turns the check off for trusted local setups.
"""

from flask import Flask, request, jsonify
from .database import Database
import threading
from concurrent.futures import ThreadPoolExecutor
import hmac
import ipaddress
import json
import argparse
import os
import secrets
import sys

app = Flask(__name__)
executor = ThreadPoolExecutor(max_workers=20)

DEFAULT_HOST = '127.0.0.1'
TOKEN_ENV = 'LIATH_API_TOKEN'
NO_AUTH_ENV = 'LIATH_NO_AUTH'


def create_app(storage_type='auto', data_dir='./data', plugins_dir=None,
               api_token=None, require_token=True, unsafe_lua=None):
    """Create and configure the Flask application.

    Args:
        storage_type: Storage backend ('auto', 'rocksdb', 'leveldb').
        data_dir: Path to the data directory.
        plugins_dir: Optional path to custom plugins directory.
        api_token: Bearer token every request must present.
        require_token: Set to False to accept requests without a token.
            When True and ``api_token`` is empty, every request is refused.
        unsafe_lua: Passed to ``Database``; see its documentation.

    Returns:
        Configured Flask application instance.
    """
    db = Database(storage_type=storage_type, data_dir=data_dir, plugins_dir=plugins_dir,
                  unsafe_lua=unsafe_lua)
    app.config['db'] = db
    app.config['LIATH_API_TOKEN'] = api_token or ''
    app.config['LIATH_REQUIRE_TOKEN'] = bool(require_token)
    return app


@app.before_request
def _require_token():
    """Reject requests that don't carry the configured bearer token."""
    if not app.config.get('LIATH_REQUIRE_TOKEN', True):
        return None
    expected = app.config.get('LIATH_API_TOKEN') or ''
    header = request.headers.get('Authorization', '')
    scheme, _, supplied = header.partition(' ')
    if (not expected or scheme.lower() != 'bearer'
            or not hmac.compare_digest(supplied.strip().encode('utf-8'), expected.encode('utf-8'))):
        return jsonify({"status": "error", "message": "Missing or invalid API token"}), 401
    return None


def execute_query(namespace, query):
    """Execute a Lua query and return JSON result.

    Internal helper function used by the /query endpoint.

    Args:
        namespace: The namespace to execute the query in.
        query: Lua code to execute.

    Returns:
        JSON string with the query result or error message.
    """
    db = app.config['db']
    try:
        result = db.execute_query(namespace, query)
        if isinstance(result, (dict, list)):
            return json.dumps(result)
        elif isinstance(result, str):
            return result
        else:
            return json.dumps({"result": str(result)})
    except Exception as e:
        return json.dumps({"status": "error", "message": str(e)})

@app.route('/login', methods=['POST'])
def login():
    """Authenticate a user.

    POST /login
    Body: {"username": "...", "password": "..."}

    Returns:
        JSON with status "success" or "error".
    """
    data = request.json
    db = app.config['db']
    if db.authenticate_user(data['username'], data['password']):
        return jsonify({"status": "success", "message": "Logged in successfully"})
    else:
        return jsonify({"status": "error", "message": "Invalid username or password"}), 401

@app.route('/create_user', methods=['POST'])
def create_user():
    """Create a new user account.

    POST /create_user
    Body: {"username": "...", "password": "..."}

    Returns:
        JSON with status "success" or "error".
    """
    data = request.json
    db = app.config['db']
    try:
        db.create_user(data['username'], data['password'])
        return jsonify({"status": "success", "message": "User created successfully"})
    except ValueError as e:
        return jsonify({"status": "error", "message": str(e)}), 400

@app.route('/query', methods=['POST'])
def query():
    """Execute a Lua query.

    POST /query
    Body: {"namespace": "...", "query": "..."}

    Returns:
        JSON with query result or error.
    """
    data = request.json
    future = executor.submit(execute_query, data['namespace'], data['query'])
    result = future.result()
    return result, 200, {'Content-Type': 'application/json'}

@app.route('/create_namespace', methods=['POST'])
def create_namespace():
    """Create a new namespace.

    POST /create_namespace
    Body: {"namespace": "..."}

    Returns:
        JSON with status "success".
    """
    data = request.json
    db = app.config['db']
    try:
        db.create_namespace(data['namespace'])
    except ValueError as e:
        return jsonify({"status": "error", "message": str(e)}), 400
    return jsonify({"status": "success", "message": f"Namespace {data['namespace']} created"})

@app.route('/list_namespaces', methods=['GET'])
def list_namespaces():
    """List all available namespaces.

    GET /list_namespaces

    Returns:
        JSON with status and list of namespace names.
    """
    db = app.config['db']
    return jsonify({"status": "success", "namespaces": db.list_namespaces()})


def run_server(host=DEFAULT_HOST, port=5000):
    """Start the HTTP server.

    Call ``create_app`` first (``main`` does both).

    Args:
        host: Host address to bind to. Defaults to '127.0.0.1'.
        port: Port number to listen on. Defaults to 5000.
    """
    app.run(host=host, port=port, threaded=True)


def _is_loopback(host):
    if host == 'localhost':
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def build_parser():
    """Return the argument parser for ``liath-server``."""
    parser = argparse.ArgumentParser(description="Liath Database Server")
    parser.add_argument('--storage', choices=['auto', 'rocksdb', 'leveldb'], default='auto',
                        help="Specify the storage backend to use")
    parser.add_argument('--data-dir', default='./data', help="Specify the data directory")
    parser.add_argument('--plugins-dir', default=None, help="Specify an additional plugins directory")
    parser.add_argument('--host', default=DEFAULT_HOST,
                        help="Address to listen on (default 127.0.0.1; use 0.0.0.0 to accept remote connections)")
    parser.add_argument('--port', type=int, default=5000, help="Specify the port to run the server on")
    parser.add_argument('--token', default=None,
                        help=f"Bearer token clients must send (default: ${TOKEN_ENV}, else a random token printed at startup)")
    parser.add_argument('--no-auth', action='store_true',
                        help=f"Accept requests without a token (or set {NO_AUTH_ENV}=1). Trusted local use only.")
    parser.add_argument('--unsafe-lua', action='store_true',
                        help="Give queries the full Lua standard library and native modules "
                             "(or set LIATH_UNSAFE_LUA=1). Trusted clients only.")
    return parser


def main(argv=None):
    """Entry point for ``liath-server``."""
    args = build_parser().parse_args(argv)
    require_token = not (args.no_auth or os.environ.get(NO_AUTH_ENV) == '1')
    token = args.token or os.environ.get(TOKEN_ENV)
    if require_token and not token:
        token = secrets.token_urlsafe(32)
        print(f"Generated API token (set {TOKEN_ENV} to choose your own): {token}", file=sys.stderr)
    if not require_token:
        print("WARNING: authentication is disabled (--no-auth).", file=sys.stderr)
        if not _is_loopback(args.host):
            print(f"WARNING: listening on {args.host} without authentication.", file=sys.stderr)

    create_app(storage_type=args.storage, data_dir=args.data_dir, plugins_dir=args.plugins_dir,
               api_token=token, require_token=require_token,
               unsafe_lua=True if args.unsafe_lua else None)
    server_thread = threading.Thread(target=run_server, args=(args.host, args.port))
    server_thread.start()
    print(f"Server is running on http://{args.host}:{args.port}")
    server_thread.join()


if __name__ == '__main__':
    main()
