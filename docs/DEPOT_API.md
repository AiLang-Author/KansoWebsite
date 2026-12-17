# Kanso Depot REST API Specification (`v1`)

Base URL: `https://kansoos.com`

A lightweight, stateless JSON API for `.kpac` package discovery, OS version compatibility checking, and direct binary downloads. Designed so the server can stay simple Python/FastAPI now and be rewritten in C later without changing client code.

---

## 1. OS Version & Compatibility Check

```http
GET /api/depot/v1/check?os_version=2026.4&arch=x86_64
```

### Query Parameters
| Parameter | Default | Description |
|---|---|---|
| `os_version` | `2026.4` | Installed KansoOS release (from `/etc/os-release`, e.g. `2026.4`) |
| `arch` | `x86_64` | Target CPU architecture |

### Response (`200 OK`)
```json
{
  "supported": true,
  "os_version": "2026.4",
  "arch": "x86_64",
  "status": "active",
  "latest_os": "2026.4",
  "abi_tag": "kanso-1",
  "package_count": 400,
  "catalog_etag": "\"a1b2c3d4e5f6...\"",
  "notes": "KansoOS 2026.4 x86_64 signed .kpac package channel."
}
```

- `status` is one of `"active"`, `"update_available"`, `"eol"`, or `"unsupported"`.
- Clients can compare `catalog_etag` locally before pulling `/api/depot/v1/packages`.

---

## 2. Package Catalog

```http
GET /api/depot/v1/packages?os_version=2026.4&arch=x86_64&category=&q=
```

### Query Parameters
| Parameter | Default | Description |
|---|---|---|
| `os_version` | `2026.4` | OS release channel |
| `arch` | `x86_64` | Target architecture |
| `category` | `""` | Optional category filter (exact match) |
| `q` | `""` | Optional case-insensitive search on `name` and `summary` |

### Caching
When `category` and `q` are omitted, sending `If-None-Match: <catalog_etag>` returns `304 Not Modified` with an empty body if the catalog has not changed.

### Response (`200 OK`)
```json
{
  "os_version": "2026.4",
  "arch": "x86_64",
  "count": 1,
  "catalog_etag": "\"a1b2c3d4e5f6...\"",
  "packages": [
    {
      "name": "wget",
      "version": "1.24.5-1",
      "os_version": "2026.4",
      "arch": "x86_64",
      "category": "Network",
      "summary": "GNU command-line file retriever",
      "description": "",
      "filename": "wget-1.24.5-1-x86_64.kpac",
      "size_bytes": 542100,
      "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
      "depends": ["glibc", "openssl"],
      "signature": "c59825f50abbdf92",
      "download_url": "/depot/files/2026.4/x86_64/wget-1.24.5-1-x86_64.kpac",
      "updated_at": "2026-12-15T19:45:00+00:00"
    }
  ]
}
```

---

## 3. Single Package Lookup

```http
GET /api/depot/v1/packages/{name}?os_version=1.0.0&arch=x86_64
```

- Returns `200 OK` with the single package JSON object above, or `404 Not Found` (`{"detail": "Package not found"}`).

---

## 4. Binary Package Download

```http
GET /depot/files/{os_version}/{arch}/{filename}
```

- Streams the raw `.kpac` file with `application/octet-stream` and `Accept-Ranges: bytes`.
- Clients should always verify `sha256` after downloading.

---

## 5. Publishing Signed Packages on the Server

Trusted Ed25519 public key fingerprint:
`c59825f50abbdf927df612060c3786b28fd8b043627d2269076065c84424f5c1`

1. Sign `.kpac` packages locally and `rsync` them to:
   `root@66.29.130.162:/opt/kansovcs/static/depot/2026.4/x86_64/`
2. Index into PostgreSQL (refuses unsigned or invalid-signature `.kpac` files):
   `ssh root@66.29.130.162 "sudo -u kansovcs bash -c 'cd /opt/kansovcs && set -a && source .env && set +a && PYTHONPATH=. .venv/bin/python deploy/depot_scan.py --os-version 2026.4 --arch x86_64'"`
