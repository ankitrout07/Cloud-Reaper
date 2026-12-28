package db

import (
	"crypto/sha256"
	"database/sql"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"sync"
	"time"

	_ "github.com/mattn/go-sqlite3"
)

type Resource struct {
	ID            string
	Name          string
	Type          string
	Region        string
	Tags          map[string]*string
	Active        bool
	IsProtected   bool
	IsUnallocated bool
	LastSeen      time.Time
	State         string
	HourlyPrice   float64
	// Provider is the cloud provider that produced this resource
	// (azure, aws, gcp, k8s). Persisted to resources.provider.
	Provider string
	// SKU and Usage are stored inside cost_attributes for the Python UI.
	SKU   string
	Usage float64
}

var (
	pool *sql.DB
	once sync.Once
)

// pathExists reports whether path exists (file or directory).
func pathExists(path string) bool {
	_, err := os.Stat(path)
	return err == nil
}

// findRepoRoot walks up from dir looking for a directory that contains
// pyproject.toml or .git — the same rule the Python side uses in
// reaper/engine/models/resources.py so both runtimes resolve the same
// <repo-root>/data/reaper.db file regardless of the process CWD.
func findRepoRoot(dir string) string {
	for {
		if pathExists(filepath.Join(dir, "pyproject.toml")) || pathExists(filepath.Join(dir, ".git")) {
			return dir
		}
		parent := filepath.Dir(dir)
		if parent == dir {
			return ""
		}
		dir = parent
	}
}

// resolveDBPath returns the SQLite file path shared with the Python runtime.
//
// Resolution order:
//  1. DATABASE_URL env-var (sqlite:/// scheme prefixes stripped)
//  2. <repo-root>/data/reaper.db, where repo-root is found by walking up from
//     the current working directory, then from the executable directory
//  3. ./data/reaper.db as a last resort
func resolveDBPath() string {
	if dbURL := os.Getenv("DATABASE_URL"); dbURL != "" {
		// Standard SQLAlchemy URLs use sqlite:///relative or sqlite:////absolute;
		// stripping the 3-slash scheme prefix preserves the leading '/' for absolute paths.
		dbURL = strings.TrimPrefix(dbURL, "sqlite:///")
		return dbURL
	}

	if cwd, err := os.Getwd(); err == nil {
		if root := findRepoRoot(cwd); root != "" {
			return filepath.Join(root, "data", "reaper.db")
		}
	}
	if exe, err := os.Executable(); err == nil {
		if root := findRepoRoot(filepath.Dir(exe)); root != "" {
			return filepath.Join(root, "data", "reaper.db")
		}
	}
	return filepath.Join(".", "data", "reaper.db")
}

func Connect() (*sql.DB, error) {
	var err error
	once.Do(func() {
		dbURL := resolveDBPath()

		// Ensure the data directory exists before opening the database.
		if dir := filepath.Dir(dbURL); dir != "" && dir != "." {
			_ = os.MkdirAll(dir, 0755)
		}

		// Embed WAL + busy_timeout pragmas in the DSN so every connection
		// automatically enables WAL journal mode (concurrent reads + one writer)
		// and waits up to 5 s on a locked write instead of returning SQLITE_BUSY
		// immediately.  synchronous=NORMAL is safe with WAL and ~3× faster than FULL.
		dsn := dbURL +
			"?_journal_mode=WAL" +
			"&_busy_timeout=5000" +
			"&_synchronous=NORMAL" +
			"&_foreign_keys=on"

		pool, err = sql.Open("sqlite3", dsn)
		if err == nil {
			err = pool.Ping()
		}
		if err == nil {
			// SQLite is single-writer.  Setting MaxOpenConns=25 means 25 goroutines
			// can hold a connection; 24 of them will block waiting for the write lock
			// and then time out.  Cap to 2: one for the writer, one spare for readers.
			// The DB_MAX_OPEN_CONNS env-var can override for Postgres use-cases.
			maxOpenConns := 2
			maxIdleConns := 2
			connMaxLifetime := 5 * time.Minute

			if val := os.Getenv("DB_MAX_OPEN_CONNS"); val != "" {
				if intVal, e := strconv.Atoi(val); e == nil && intVal > 0 {
					maxOpenConns = intVal
				}
			}
			if val := os.Getenv("DB_MAX_IDLE_CONNS"); val != "" {
				if intVal, e := strconv.Atoi(val); e == nil && intVal >= 0 {
					maxIdleConns = intVal
				}
			}
			if val := os.Getenv("DB_CONN_MAX_LIFETIME_MINUTES"); val != "" {
				if intVal, e := strconv.Atoi(val); e == nil && intVal > 0 {
					connMaxLifetime = time.Duration(intVal) * time.Minute
				}
			}

			pool.SetMaxOpenConns(maxOpenConns)
			pool.SetMaxIdleConns(maxIdleConns)
			pool.SetConnMaxLifetime(connMaxLifetime)

			// Ensure the resources table exists when Go starts before Python's ORM
			// has initialized a fresh SQLite database.
			_, err = pool.Exec(`
				CREATE TABLE IF NOT EXISTS resources (
					id VARCHAR PRIMARY KEY,
					provider VARCHAR NOT NULL,
					resource_type VARCHAR NOT NULL,
					region VARCHAR NOT NULL,
					cost_attributes JSON NOT NULL,
					last_scanned DATETIME
				);
				CREATE INDEX IF NOT EXISTS ix_resources_lookup
					ON resources (provider, resource_type, region, last_scanned);
			`)
		}
	})
	return pool, err
}

// resourcesUpsertSQL writes to the `resources` table using the CloudResource
// schema owned by the Python ORM (reaper/engine/models/resources.py):
//
//	id, provider, resource_type, region, cost_attributes (JSON), last_scanned
//
// All Go-specific fields (name, tags, status, sku, usage, protection flags)
// are packed into the cost_attributes JSON blob so the Python inventory
// endpoint can serve them without a schema migration.
const resourcesUpsertSQL = `
	INSERT INTO resources (id, provider, resource_type, region, cost_attributes, last_scanned)
	VALUES (?, ?, ?, ?, ?, ?)
	ON CONFLICT (id) DO UPDATE SET
		provider = EXCLUDED.provider,
		resource_type = EXCLUDED.resource_type,
		region = EXCLUDED.region,
		cost_attributes = EXCLUDED.cost_attributes,
		last_scanned = EXCLUDED.last_scanned
`

// formatSQLiteTime renders t in the "YYYY-MM-DD HH:MM:SS.ffffff" format that
// SQLAlchemy's SQLite DATETIME type expects, so Python can parse last_scanned
// back into a datetime object.
func formatSQLiteTime(t time.Time) string {
	if t.IsZero() {
		t = time.Now().UTC()
	}
	return t.UTC().Format("2006-01-02 15:04:05.000000")
}

// resourceStatus maps the scraper flags onto the status vocabulary the
// Python inventory UI understands (Active / Idle / Stopped / Unassociated).
func resourceStatus(r Resource) string {
	switch {
	case r.IsUnallocated:
		return "Unassociated"
	case !r.Active:
		return "Stopped"
	case r.Usage > 0 && r.Usage < 5.0:
		return "Idle"
	default:
		return "Active"
	}
}

// tagsToStringMap converts the db.Resource tag shape (map[string]*string)
// into the plain map[string]string stored inside cost_attributes.
func tagsToStringMap(in map[string]*string) map[string]string {
	if len(in) == 0 {
		return map[string]string{}
	}
	out := make(map[string]string, len(in))
	for k, v := range in {
		if v != nil {
			out[k] = *v
		}
	}
	return out
}

// buildCostAttributes packs every Go-side field the Python UI reads into the
// cost_attributes JSON document. Keys mirror what
// routers/resources.py::_read_inventory_from_db and the FinOps k8s loaders
// expect (name, type, status, tags, size, sku, kind, estimated_cost,
// cpu_utilization, usage, can_dismiss, dismissed, dismiss_reason, ...).
func buildCostAttributes(r Resource) ([]byte, error) {
	attrs := map[string]any{
		"name":           r.Name,
		"type":           r.Type,
		"status":         resourceStatus(r),
		"tags":           tagsToStringMap(r.Tags),
		"active":         r.Active,
		"is_protected":   r.IsProtected,
		"is_unallocated": r.IsUnallocated,
		"can_dismiss":    r.IsUnallocated || !r.Active,
	}
	if r.SKU != "" {
		attrs["sku"] = r.SKU
	}
	if r.Usage != 0 {
		attrs["usage"] = r.Usage
		attrs["cpu_utilization"] = r.Usage
	}
	if r.HourlyPrice > 0 {
		attrs["hourly_price"] = r.HourlyPrice
		attrs["estimated_cost"] = r.HourlyPrice * 730.0
	}
	return json.Marshal(attrs)
}

// resourceUpsertArgs returns the positional arguments for resourcesUpsertSQL.
func resourceUpsertArgs(r Resource) ([]any, error) {
	attrsJSON, err := buildCostAttributes(r)
	if err != nil {
		return nil, fmt.Errorf("error marshaling cost_attributes: %w", err)
	}
	provider := r.Provider
	if provider == "" {
		provider = "unknown"
	}
	return []any{
		r.ID,
		provider,
		r.Type,
		r.Region,
		string(attrsJSON),
		formatSQLiteTime(r.LastSeen),
	}, nil
}

func UpsertResources(resources []Resource) error {
	db, err := Connect()
	if err != nil {
		return err
	}

	tx, err := db.Begin()
	if err != nil {
		return err
	}
	defer tx.Rollback()

	stmt, err := tx.Prepare(resourcesUpsertSQL)
	if err != nil {
		return err
	}
	defer stmt.Close()

	for _, r := range resources {
		args, err := resourceUpsertArgs(r)
		if err != nil {
			return err
		}
		if _, err = stmt.Exec(args...); err != nil {
			return fmt.Errorf("error in batch exec: %w", err)
		}
	}

	return tx.Commit()
}

// CleanupInactiveResources removes snapshot rows that were not refreshed by
// the latest scan (last_scanned older than the scan start watermark).
func CleanupInactiveResources(lastScanStart time.Time) error {
	db, err := Connect()
	if err != nil {
		return err
	}
	_, err = db.Exec("DELETE FROM resources WHERE last_scanned < ?", formatSQLiteTime(lastScanStart))
	return err
}

func AddBusinessMetric(metricName string, value float64, unit string) error {
	db, err := Connect()
	if err != nil {
		return err
	}
	_, err = db.Exec("INSERT INTO business_metrics (metric_name, value, unit, date) VALUES (?, ?, ?, ?)",
		metricName, value, unit, time.Now())
	return err
}

func AddCostHistory(resourceID string, cost float64, costType string) error {
	db, err := Connect()
	if err != nil {
		return err
	}
	_, err = db.Exec("INSERT INTO cost_history (resource_id, cost, cost_type, currency, date) VALUES (?, ?, ?, ?, ?)",
		resourceID, cost, costType, "USD", time.Now())
	return err
}

// AppendSignedActionLog appends a hash-chained audit entry to action_logs.
//
// The Python ActionLog model only has (resource_id, action_type, status,
// details, timestamp) — there are no previous_hash/signature columns, and
// resource_id is a FK into legacy_resources which Go-scanned IDs never
// populate.  The chain data is therefore embedded inside `details` as a
// JSON document and resource_id is written as NULL so the FK constraint
// (enforced via PRAGMA foreign_keys) is never violated.
func AppendSignedActionLog(resourceID, actionType, details string) error {
	db, err := Connect()
	if err != nil {
		return err
	}

	var previousHash string
	var lastDetails string
	err = db.QueryRow("SELECT details FROM action_logs ORDER BY id DESC LIMIT 1").Scan(&lastDetails)
	if err != nil && err != sql.ErrNoRows {
		return err
	}
	previousHash = "0000000000000000000000000000000000000000000000000000000000000000"
	if err == nil {
		var payload struct {
			Signature string `json:"signature"`
		}
		if json.Unmarshal([]byte(lastDetails), &payload) == nil && payload.Signature != "" {
			previousHash = payload.Signature
		}
	}

	timestamp := time.Now().UTC()
	rawStr := fmt.Sprintf("%s|%s|%s|%s|%s", resourceID, actionType, details, timestamp.Format(time.RFC3339Nano), previousHash)
	hasher := sha256.New()
	hasher.Write([]byte(rawStr))
	signature := hex.EncodeToString(hasher.Sum(nil))

	detailsJSON, err := json.Marshal(map[string]any{
		"resource_id":    resourceID,
		"details":        details,
		"previous_hash":  previousHash,
		"signature":      signature,
		"signed_payload": rawStr,
	})
	if err != nil {
		return err
	}

	_, err = db.Exec("INSERT INTO action_logs (resource_id, action_type, status, details, timestamp) VALUES (NULL, ?, ?, ?, ?)",
		actionType, "SUCCESS", string(detailsJSON), timestamp.UTC().Format("2006-01-02 15:04:05.000000"))
	return err
}

// parseSQLiteTime parses the timestamp formats used across the shared DB:
// SQLAlchemy's "YYYY-MM-DD HH:MM:SS.ffffff" and RFC3339 variants.
func parseSQLiteTime(s string) (time.Time, error) {
	layouts := []string{
		"2006-01-02 15:04:05.999999",
		"2006-01-02 15:04:05",
		time.RFC3339Nano,
		time.RFC3339,
	}
	for _, layout := range layouts {
		if t, err := time.Parse(layout, s); err == nil {
			return t, nil
		}
	}
	return time.Time{}, fmt.Errorf("unrecognized timestamp: %q", s)
}

func GetAllResources(database *sql.DB) ([]Resource, error) {
	rows, err := database.Query("SELECT id, provider, resource_type, region, cost_attributes, last_scanned FROM resources")
	if err != nil {
		return nil, err
	}
	defer rows.Close()

	var resources []Resource
	for rows.Next() {
		var r Resource
		var resourceType, attrsJSON, lastScanned string
		err := rows.Scan(&r.ID, &r.Provider, &resourceType, &r.Region, &attrsJSON, &lastScanned)
		if err != nil {
			return nil, err
		}

		var attrs map[string]any
		if attrsJSON != "" {
			if err := json.Unmarshal([]byte(attrsJSON), &attrs); err != nil {
				attrs = map[string]any{}
			}
		} else {
			attrs = map[string]any{}
		}

		if name, ok := attrs["name"].(string); ok {
			r.Name = name
		}
		if r.Name == "" {
			r.Name = r.ID
		}
		if typ, ok := attrs["type"].(string); ok && typ != "" {
			r.Type = typ
		} else {
			r.Type = resourceType
		}
		if sku, ok := attrs["sku"].(string); ok {
			r.SKU = sku
		}
		if usage, ok := attrs["usage"].(float64); ok {
			r.Usage = usage
		} else if cpu, ok := attrs["cpu_utilization"].(float64); ok {
			r.Usage = cpu
		}
		if hp, ok := attrs["hourly_price"].(float64); ok {
			r.HourlyPrice = hp
		}
		r.Active, _ = attrs["active"].(bool)
		r.IsProtected, _ = attrs["is_protected"].(bool)
		r.IsUnallocated, _ = attrs["is_unallocated"].(bool)
		if tags, ok := attrs["tags"].(map[string]any); ok {
			r.Tags = make(map[string]*string, len(tags))
			for k, v := range tags {
				if s, ok := v.(string); ok {
					s := s
					r.Tags[k] = &s
				}
			}
		}
		if lastScanned != "" {
			if t, err := parseSQLiteTime(lastScanned); err == nil {
				r.LastSeen = t
			}
		}

		r.State = resourceStatus(r)

		resources = append(resources, r)
	}

	return resources, nil
}

func GetActiveCloudCredentials(provider string) (map[string]interface{}, error) {
	db, err := Connect()
	if err != nil {
		return nil, err
	}

	var credsJSON string
	err = db.QueryRow("SELECT credentials FROM cloud_connections WHERE provider_type = ? AND is_active = true LIMIT 1", provider).Scan(&credsJSON)
	if err != nil {
		return nil, err
	}

	var creds map[string]interface{}
	if err := json.Unmarshal([]byte(credsJSON), &creds); err != nil {
		return nil, err
	}

	_ = AppendSignedActionLog("SYSTEM", "VAULT_READ", fmt.Sprintf("Authorized key read for provider: %s", provider))

	return creds, nil
}
