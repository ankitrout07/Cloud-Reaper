// Package bridge — server.go
//
// Go Engine HTTP Bridge
// ======================
// When run with --mode serve, the Go binary stays resident as an HTTP server
// on loopback (default :7070). Python calls it via httpx instead of forking a
// new process for each scan, eliminating per-request fork + exec overhead.
//
// Endpoints
// ----------
//   GET  /health          → {"status":"ok","engine":"cloud-reaper-go"}
//   POST /scan            → JSON body {"subscription_id":"…","provider":"azure"}
//                           Returns the same scanResult JSON as --mode scan.
//   GET  /prices?provider=azure
//                         → Same price list as --mode prices.
//
// Concurrency model
// ------------------
// Each POST /scan request is handled in its own goroutine. Because the Go
// runtime is already running, there is no process-spawn penalty. The
// AzureScraper and BatchUpsert calls are goroutine-safe; ResourcePool is a
// sync.Pool, so concurrent scans share the pre-allocated backing arrays.
//
// Python side
// ------------
// bootstrap.py spawns the binary with --mode serve --port 7070 once at
// startup. Subsequent calls from app_async.py use asyncio httpx:
//
//   async with httpx.AsyncClient() as client:
//       resp = await client.post("http://127.0.0.1:7070/scan",
//                               json={"subscription_id": sub_id})
//       data = resp.json()

package bridge

import (
	"encoding/json"
	"fmt"
	"net/http"
	"os"
	"strconv"
	"strings"
	"time"

	"cloud-reaper/engine-go/internal/anomaly"
	"cloud-reaper/engine-go/internal/background"
	"cloud-reaper/engine-go/internal/calculator"
	"cloud-reaper/engine-go/internal/collectors"
	"cloud-reaper/engine-go/internal/db"
	"cloud-reaper/engine-go/internal/rag"
	"cloud-reaper/engine-go/internal/ratelimiter"
	"cloud-reaper/engine-go/internal/streaming"
	"cloud-reaper/engine-go/internal/websocket"
)

// scanRequest is the POST /scan request body.
type scanRequest struct {
	SubscriptionID string `json:"subscription_id"`
	Provider       string `json:"provider"` // defaults to "azure"
}

// scanResult mirrors main_cli.go's scanResult so the JSON shape is identical.
type scanResult struct {
	UserName         string             `json:"user_name"`
	SubscriptionName string             `json:"subscription_name"`
	OrphanedDisks    []orphanedResource `json:"orphaned_disks"`
	OrphanedSnaps    []orphanedResource `json:"orphaned_snapshots"`
	ActiveVMs        []string           `json:"active_vms"`
	VMReports        []vmReport         `json:"vm_reports"`
	// Bridge-only fields
	DBStats db.BatchUpsertStats `json:"db_stats"`
}

type vmReport struct {
	Name          string            `json:"name"`
	Size          string            `json:"size"`
	Usage         float64           `json:"usage"`
	UsageHistory  []float64         `json:"usage_history"`
	NetworkIn     float64           `json:"network_in"`
	NetworkOut    float64           `json:"network_out"`
	DiskIOPS      float64           `json:"disk_iops"`
	ID            string            `json:"id"`
	Tags          map[string]string `json:"tags"`
	IsUnallocated bool              `json:"is_unallocated"`
}

type orphanedResource struct {
	Name string            `json:"name"`
	Tags map[string]string `json:"tags"`
}

// RunBridgeServer starts the HTTP bridge and blocks until the process exits.
func RunBridgeServer(port int) {
	mux := http.NewServeMux()
	mux.HandleFunc("/health", handleHealth)
	mux.HandleFunc("/scan", handleScan)
	mux.HandleFunc("/prices", handlePrices)
	mux.HandleFunc("/prices/parallel", handleParallelPrices)

	// Infrastructure topology graph endpoints (Cytoscape.js compatible)
	mux.HandleFunc("/api/v1/topology/graph", handleTopologyGraph)
	mux.HandleFunc("/api/v1/topology/scan", handleTopologyScan)

	// Real-time streaming pipeline endpoints (/stream/*)
	// Replaces Python realtime_refresh.py threading loop with sub-ms Go workers.
	streaming.RegisterStreamHandlers(mux)

	addr := fmt.Sprintf("127.0.0.1:%d", port)
	fmt.Printf("[bridge] Go engine HTTP bridge listening on http://%s\n", addr)

	server := &http.Server{
		Addr:         addr,
		Handler:      mux,
		ReadTimeout:  120 * time.Second,
		WriteTimeout: 300 * time.Second,
		IdleTimeout:  60 * time.Second,
	}
	if err := server.ListenAndServe(); err != nil && err != http.ErrServerClosed {
		fmt.Fprintf(os.Stderr, "[bridge] fatal: %v\n", err)
		os.Exit(1)
	}
}

// RunUnifiedServer starts a collapsed single-process HTTP engine serving all
// sidecar APIs (bridge, tasks, ratelimiter, RAG, calculator, anomaly, websocket).
// This eliminates the microservice mesh for local and single-host use.
func RunUnifiedServer(port int) {
	primaryMux := http.NewServeMux()
	primaryMux.HandleFunc("/scan", handleScan)
	primaryMux.HandleFunc("/prices", handlePrices)
	primaryMux.HandleFunc("/prices/parallel", handleParallelPrices)
	primaryMux.HandleFunc("/api/v1/topology/graph", handleTopologyGraph)
	primaryMux.HandleFunc("/api/v1/topology/scan", handleTopologyScan)
	streaming.RegisterStreamHandlers(primaryMux)

	taskMux := http.NewServeMux()
	background.RegisterTaskHandlers(taskMux)

	rateMux := http.NewServeMux()
	ratelimiter.RegisterRateLimiterHandlers(rateMux)

	ragMux := http.NewServeMux()
	rag.RegisterRAGHandlers(ragMux)

	calcMux := http.NewServeMux()
	calculator.RegisterCalculatorHandlers(calcMux)

	anomalyMux := http.NewServeMux()
	anomaly.RegisterAnomalyHandlers(anomalyMux)

	wsMux := http.NewServeMux()
	websocket.RegisterBatcherHandlers(wsMux)

	unifiedHandler := http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		path := r.URL.Path
		if path == "/health" {
			w.Header().Set("Content-Type", "application/json")
			_ = json.NewEncoder(w).Encode(map[string]interface{}{
				"status": "ok",
				"engine": "cloud-reaper-go",
				"mode":   "unified",
				"services": map[string]string{
					"bridge":      "ok",
					"tasks":       "ok",
					"ratelimiter": "ok",
					"rag":         "ok",
					"calculator":  "ok",
					"anomaly":     "ok",
					"websocket":   "ok",
					"streaming":   "ok",
				},
			})
			return
		}
		if strings.HasPrefix(path, "/api/tasks") {
			taskMux.ServeHTTP(w, r)
			return
		}
		if strings.HasPrefix(path, "/api/ratelimit") {
			rateMux.ServeHTTP(w, r)
			return
		}
		if strings.HasPrefix(path, "/api/rag") {
			ragMux.ServeHTTP(w, r)
			return
		}
		if strings.HasPrefix(path, "/api/calculator") {
			calcMux.ServeHTTP(w, r)
			return
		}
		if strings.HasPrefix(path, "/api/anomaly") {
			anomalyMux.ServeHTTP(w, r)
			return
		}
		if strings.HasPrefix(path, "/api/ws") {
			wsMux.ServeHTTP(w, r)
			return
		}
		primaryMux.ServeHTTP(w, r)
	})

	addr := fmt.Sprintf("0.0.0.0:%d", port)
	fmt.Printf("[unified-engine] Go unified engine listening on http://%s (all sidecars collapsed into single process)\n", addr)

	server := &http.Server{
		Addr:         addr,
		Handler:      unifiedHandler,
		ReadTimeout:  120 * time.Second,
		WriteTimeout: 300 * time.Second,
		IdleTimeout:  60 * time.Second,
	}
	if err := server.ListenAndServe(); err != nil && err != http.ErrServerClosed {
		fmt.Fprintf(os.Stderr, "[unified-engine] fatal: %v\n", err)
		os.Exit(1)
	}
}

func handleHealth(w http.ResponseWriter, r *http.Request) {
	w.Header().Set("Content-Type", "application/json")
	_ = json.NewEncoder(w).Encode(map[string]string{
		"status": "ok",
		"engine": "cloud-reaper-go",
	})
}

// handleScan runs a full cloud scan and persists via BatchUpsert in-process.
// POST /scan  body: {"subscription_id":"…","provider":"azure"}
func handleScan(w http.ResponseWriter, r *http.Request) {
	if r.Method != http.MethodPost {
		http.Error(w, `{"error":"POST required"}`, http.StatusMethodNotAllowed)
		return
	}

	var req scanRequest
	if err := json.NewDecoder(r.Body).Decode(&req); err != nil {
		http.Error(w, `{"error":"invalid JSON body"}`, http.StatusBadRequest)
		return
	}

	if req.SubscriptionID == "" {
		req.SubscriptionID = os.Getenv("AZURE_SUBSCRIPTION_ID")
	}
	if req.Provider == "" {
		req.Provider = "azure"
	}

	// Validate provider
	validProviders := map[string]bool{"azure": true, "aws": true, "gcp": true, "k8s": true}
	if !validProviders[strings.ToLower(req.Provider)] {
		writeError(w, http.StatusBadRequest, fmt.Sprintf("invalid provider: %s (must be azure, aws, gcp, or k8s)", req.Provider))
		return
	}

	provider := strings.ToLower(req.Provider)

	// Dispatch to the provider-specific scraper instead of always using Azure.
	scraper, err := collectors.NewProvider(provider)
	if err != nil {
		writeError(w, http.StatusBadRequest, err.Error())
		return
	}

	// Build the credential map: request fields first, then merge any active
	// cloud connection stored in the shared SQLite vault (cloud_connections).
	creds := map[string]string{
		"subscription_id": req.SubscriptionID,
		"provider":        provider,
	}
	if stored, credErr := db.GetActiveCloudCredentials(provider); credErr == nil {
		for k, v := range stored {
			if s, ok := v.(string); ok && creds[k] == "" {
				creds[k] = s
			}
		}
	}

	// For Azure a subscription ID is mandatory (request or stored vault);
	// for AWS/GCP the stored/request credentials are validated by Authenticate.
	if provider == "azure" && creds["subscription_id"] == "" {
		writeError(w, http.StatusBadRequest, "subscription_id is required for azure (or set AZURE_SUBSCRIPTION_ID / add a cloud connection)")
		return
	}
	if creds["subscription_id"] == "" {
		delete(creds, "subscription_id")
	}

	if err := scraper.Authenticate(creds); err != nil {
		writeError(w, http.StatusUnauthorized, fmt.Sprintf("authenticate: %v", err))
		return
	}

	resources, err := scraper.ScanResources()
	if err != nil {
		writeError(w, http.StatusInternalServerError, fmt.Sprintf("scan: %v", err))
		return
	}

	// ── Zero-allocation SQLite flush ──────────────────────────────────────────
	// BatchUpsert acquires a pooled []models.Resource buffer, copies resources
	// into it, runs a single SQLite upsert transaction, then returns the buffer
	// to the pool.  Zero heap allocations in steady state.
	stats, upsertErr := db.BatchUpsert(resources)
	if upsertErr != nil {
		// Non-fatal: Python still gets the JSON payload even if DB write fails.
		fmt.Fprintf(os.Stderr, "[bridge][warn] BatchUpsert: %v\n", upsertErr)
	}
	// ─────────────────────────────────────────────────────────────────────────

	result := scanResult{
		SubscriptionName: req.SubscriptionID,
		OrphanedDisks:    []orphanedResource{},
		OrphanedSnaps:    []orphanedResource{},
		ActiveVMs:        []string{},
		VMReports:        []vmReport{},
		DBStats:          stats,
	}
	if provider == "azure" {
		result.UserName = collectors.GetAzureUserName()
	} else {
		result.UserName = provider
	}

	for _, res := range resources {
		switch res.Type {
		case "VirtualMachine":
			result.ActiveVMs = append(result.ActiveVMs, res.Name)
			result.VMReports = append(result.VMReports, vmReport{
				Name:          res.Name,
				Size:          res.SKU,
				Usage:         res.Usage,
				UsageHistory:  []float64{res.Usage},
				ID:            res.ID,
				Tags:          res.Tags,
				IsUnallocated: res.IsUnallocated,
			})
		case "OrphanedDisk":
			result.OrphanedDisks = append(result.OrphanedDisks, orphanedResource{
				Name: res.Name,
				Tags: res.Tags,
			})
		}
	}

	w.Header().Set("Content-Type", "application/json")
	_ = json.NewEncoder(w).Encode(result)
}

// handlePrices returns the same price list as --mode prices.
// GET /prices?provider=azure
func handlePrices(w http.ResponseWriter, r *http.Request) {
	provider := strings.ToLower(r.URL.Query().Get("provider"))
	if provider == "" {
		provider = "azure"
	}

	// Validate provider
	validProviders := map[string]bool{"azure": true, "aws": true, "gcp": true}
	if !validProviders[provider] {
		writeError(w, http.StatusBadRequest, fmt.Sprintf("invalid provider: %s (must be azure, aws, or gcp)", provider))
		return
	}

	skus := []string{
		"Standard_B2s", "Standard_D2s_v3", "Standard_D4s_v3",
		"Standard_D4s_v5", "Standard_E4s_v3",
	}
	regions := []string{"eastus", "westus2", "westeurope"}

	var prices []map[string]any
	for _, skuName := range skus {
		for _, region := range regions {
			var price float64
			var err error
			switch provider {
			case "aws":
				price, err = collectors.FetchAWSPrice(skuName, region)
			case "gcp":
				price, err = collectors.FetchGCPPrice(skuName, region)
			default:
				price, err = collectors.FetchAzurePrice(skuName, region)
			}
			entry := map[string]any{
				"sku":    skuName,
				"region": region,
				"price":  price,
			}
			if err != nil {
				entry["error"] = err.Error()
			}
			prices = append(prices, entry)
		}
	}

	w.Header().Set("Content-Type", "application/json")
	_ = json.NewEncoder(w).Encode(map[string]any{"prices": prices})
}

func writeError(w http.ResponseWriter, code int, msg string) {
	w.Header().Set("Content-Type", "application/json")
	w.WriteHeader(code)
	_ = json.NewEncoder(w).Encode(map[string]string{"error": msg})
}

// handleParallelPrices provides high-performance parallel price scraping
// POST /prices/parallel body: {"services":[...],"concurrency":10,"region":""}
func handleParallelPrices(w http.ResponseWriter, r *http.Request) {
	if r.Method != http.MethodPost {
		http.Error(w, `{"error":"POST required"}`, http.StatusMethodNotAllowed)
		return
	}

	var req struct {
		Services    []string `json:"services"`
		Concurrency int      `json:"concurrency"`
		Region      string   `json:"region"`
	}

	if err := json.NewDecoder(r.Body).Decode(&req); err != nil {
		http.Error(w, `{"error":"invalid JSON body"}`, http.StatusBadRequest)
		return
	}

	// Get default concurrency from environment variable
	defaultConcurrency := 10
	if envConcurrency := os.Getenv("GO_PRICE_SCRAPER_CONCURRENCY"); envConcurrency != "" {
		if val, err := strconv.Atoi(envConcurrency); err == nil && val > 0 {
			defaultConcurrency = val
		}
	}

	// Set defaults
	if req.Concurrency == 0 {
		req.Concurrency = defaultConcurrency
	}
	if len(req.Services) == 0 {
		req.Services = collectors.AzureRetailServiceNames
	}

	// Get default rate limit from environment variable
	defaultRateLimit := 10
	if envRateLimit := os.Getenv("GO_RATE_LIMIT_REQUESTS_PER_SECOND"); envRateLimit != "" {
		if val, err := strconv.Atoi(envRateLimit); err == nil && val > 0 {
			defaultRateLimit = val
		}
	}

	// Create parallel price client with configurable rate limit
	client := collectors.NewParallelPriceClientWithRateLimit(req.Concurrency, defaultRateLimit)

	var prices []map[string]interface{}
	var err error

	if req.Region != "" {
		// Regional price fetch
		prices = client.GetPricesByRegion(req.Services, req.Region)
	} else {
		// Global catalog price fetch
		prices = client.GetCatalogPrices()
	}

	response := map[string]interface{}{
		"prices":      prices,
		"count":       len(prices),
		"region":      req.Region,
		"concurrency": req.Concurrency,
		"rate_limit":  defaultRateLimit,
	}

	if err != nil {
		response["error"] = err.Error()
	}

	w.Header().Set("Content-Type", "application/json")
	_ = json.NewEncoder(w).Encode(response)
}
