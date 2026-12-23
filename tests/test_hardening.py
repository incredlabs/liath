"""Tests for the Lua sandbox, namespace validation, plugin path checks,
password handling and HTTP server authentication."""

import hashlib
import os

import pytest

from liath import server
from liath.database import Database, validate_namespace_name
from liath.plugin_base import safe_join
from liath.plugins.backup_restore_plugin import BackupRestorePlugin
from liath.plugins.file_plugin import FilePlugin


def _make_db(data_dir, **kwargs):
    os.makedirs(data_dir, exist_ok=True)
    db = Database(data_dir=str(data_dir), storage_type='leveldb', **kwargs)
    # The monitoring plugin starts a non-daemon thread per query; not needed here.
    db.plugins.pop('monitor', None)
    return db


@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv('LIATH_UNSAFE_LUA', raising=False)
    d = _make_db(tmp_path / 'data')
    yield d
    d.close()


# --- Lua sandbox -----------------------------------------------------------

@pytest.mark.parametrize('expr', [
    'io', 'debug', 'dofile', 'loadfile', 'os.execute', 'os.getenv', 'os.remove',
    'package.loadlib', 'package.loaded.io', 'package.loaded.debug',
])
def test_sandbox_removes_host_access(db, expr):
    assert db.execute_query('default', f'return ({expr} == nil) and "yes" or "no"') == 'yes'


def test_sandbox_keeps_safe_os_functions(db):
    assert db.execute_query('default', 'return type(os.time())') == 'number'


def test_sandbox_blocks_python_escape_hatches(db):
    assert db.execute_query('default', 'return (python == nil or python.eval == nil) and "yes" or "no"') == 'yes'
    assert db.execute_query('default', 'return (python == nil or python.builtins == nil) and "yes" or "no"') == 'yes'
    with pytest.raises(Exception):
        db.execute_query('default', 'return db.__class__')


def test_sandbox_refuses_bytecode(db):
    result = db.execute_query('default', '''
        local ok, err = load(string.dump(function() return 1 end))
        return (ok == nil) and "yes" or "no"
    ''')
    assert result == 'yes'


def test_sandbox_still_runs_normal_queries(db):
    result = db.execute_query('default', '''
        db:put("k", "v")
        local f = load("return 1 + 1")
        return {db:get("k"), tostring(f())}
    ''')
    assert result == ["v", "2"]


def test_unsafe_lua_opt_in(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    d = _make_db(tmp_path / 'data', unsafe_lua=True)
    try:
        assert d.execute_query('default', 'return (io ~= nil) and "yes" or "no"') == 'yes'
    finally:
        d.close()


def test_unsafe_lua_env_var(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv('LIATH_UNSAFE_LUA', '1')
    d = _make_db(tmp_path / 'data')
    try:
        assert d.unsafe_lua is True
    finally:
        d.close()


# --- Namespace names -------------------------------------------------------

@pytest.mark.parametrize('name', ['default', 'users', 'my-ns_2', 'A1'])
def test_valid_namespace_names(name):
    assert validate_namespace_name(name) == name


@pytest.mark.parametrize('name', [
    '', '../x', 'a/b', 'a\\b', '.hidden', '..', 'x"y', 'a b', '-x', '_x',
    'a' * 65, 'auth', None, 'ns\n',
])
def test_invalid_namespace_names(db, name):
    with pytest.raises(ValueError):
        db.create_namespace(name)


def test_invalid_names_in_metadata_are_skipped(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    data = tmp_path / 'data'
    data.mkdir()
    (data / 'metadata.json').write_text('{"good": {"packages": []}, "../bad": {"packages": []}}')
    with pytest.warns(UserWarning):
        d = _make_db(data)
    try:
        assert d.list_namespaces() == ['good']
        assert not (tmp_path / 'bad.db').exists()
    finally:
        d.close()


# --- Plugin paths ----------------------------------------------------------

def test_safe_join(tmp_path):
    assert safe_join(str(tmp_path), 'a.txt') == os.path.join(os.path.realpath(tmp_path), 'a.txt')
    for bad in ['../x', '/etc/passwd', 'a/../../x', '', '.']:
        with pytest.raises(ValueError):
            safe_join(str(tmp_path), bad)


def test_file_plugin_stays_in_its_folder(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    plugin = FilePlugin()
    plugin.initialize({'namespace': 'default', 'data_dir': 'data'})
    plugin.write('note.txt', 'hi')
    assert plugin.read('note.txt') == 'hi'
    (tmp_path / 'outside.txt').write_text('secret')
    with pytest.raises(ValueError):
        plugin.read('../../../outside.txt')
    with pytest.raises(ValueError):
        plugin.write(str(tmp_path / 'x.txt'), 'nope')
    with pytest.raises(ValueError):
        plugin.delete('../../../outside.txt')
    assert (tmp_path / 'outside.txt').exists()


def test_backup_restore_rejects_paths(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / 'data' / 'default').mkdir(parents=True)
    (tmp_path / 'elsewhere').mkdir()
    plugin = BackupRestorePlugin()
    plugin.initialize({'namespace': 'default'})
    for bad in ['../../elsewhere', '/tmp', '..', 'a/b']:
        assert plugin.restore_backup(bad)['status'] == 'error'
    assert (tmp_path / 'data' / 'default').is_dir()


# --- Passwords -------------------------------------------------------------

def test_passwords_are_hashed(db):
    db.create_user('alice', 's3cret')
    stored = db.auth_db.get('alice')
    assert stored.startswith('v1$') and 's3cret' not in stored
    assert db.authenticate_user('alice', 's3cret')
    assert not db.authenticate_user('alice', 'wrong')
    assert not db.authenticate_user('nobody', 's3cret')


def test_legacy_plaintext_password_is_migrated(db):
    db.auth_db.put('bob', 'oldpass')
    assert not db.authenticate_user('bob', 'nope')
    assert db.auth_db.get('bob') == 'oldpass'
    assert db.authenticate_user('bob', 'oldpass')
    assert db.auth_db.get('bob').startswith('v1$')
    assert db.authenticate_user('bob', 'oldpass')


def test_password_check_uses_constant_time_compare(db, monkeypatch):
    calls = []
    import hmac as hmac_mod
    real = hmac_mod.compare_digest

    def spy(a, b):
        calls.append(1)
        return real(a, b)

    monkeypatch.setattr('liath.database.hmac.compare_digest', spy)
    db.create_user('carol', 'pw')
    db.authenticate_user('carol', 'pw')
    assert calls


# --- HTTP server -----------------------------------------------------------

@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / 'data').mkdir()
    app = server.create_app(storage_type='leveldb', data_dir=str(tmp_path / 'data'),
                            api_token='test-token')
    app.config['db'].plugins.pop('monitor', None)
    yield app.test_client()
    app.config['db'].close()


def test_server_defaults_to_loopback():
    args = server.build_parser().parse_args([])
    assert args.host == '127.0.0.1'
    assert args.no_auth is False and args.unsafe_lua is False


def test_server_requires_token(client):
    body = {'namespace': 'default', 'query': 'return 1'}
    assert client.post('/query', json=body).status_code == 401
    assert client.post('/query', json=body, headers={'Authorization': 'Bearer wrong'}).status_code == 401
    assert client.get('/list_namespaces').status_code == 401
    assert client.post('/create_user', json={'username': 'u', 'password': 'p'}).status_code == 401
    ok = client.post('/query', json=body, headers={'Authorization': 'Bearer test-token'})
    assert ok.status_code == 200


def test_server_without_token_configured_refuses(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / 'data').mkdir()
    app = server.create_app(storage_type='leveldb', data_dir=str(tmp_path / 'data'), api_token=None)
    try:
        assert app.test_client().get('/list_namespaces').status_code == 401
    finally:
        app.config['db'].close()


def test_server_no_auth_opt_out(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / 'data').mkdir()
    app = server.create_app(storage_type='leveldb', data_dir=str(tmp_path / 'data'),
                            require_token=False)
    try:
        assert app.test_client().get('/list_namespaces').status_code == 200
    finally:
        app.config['db'].close()


def test_server_rejects_bad_namespace_name(client):
    r = client.post('/create_namespace', json={'namespace': '../x'},
                    headers={'Authorization': 'Bearer test-token'})
    assert r.status_code == 400


def test_sandbox_allows_pure_lua_modules_but_not_native(db, tmp_path):
    version = db.execute_query('default', 'return _VERSION:match("%d+%.%d+")')
    mod_dir = tmp_path / 'data' / 'namespaces' / 'default' / 'share' / 'lua' / version
    mod_dir.mkdir(parents=True, exist_ok=True)
    (mod_dir / 'greet.lua').write_text('return { hi = function() return "hello" end }')
    assert db.execute_query('default', 'return require("greet").hi()') == 'hello'
    assert db.execute_query('default', 'return package.cpath') == ''
