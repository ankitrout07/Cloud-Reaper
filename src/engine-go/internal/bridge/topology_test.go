package bridge

import (
	"path/filepath"
	"testing"
	"time"

	"cloud-reaper/engine-go/internal/db"
)

func strPtr(s string) *string { return &s }

func TestBuildTopologyFromDB_CloudResourceSchema(t *testing.T) {
	tmpDB := filepath.Join(t.TempDir(), "topology_test.db")
	t.Setenv("DATABASE_URL", "sqlite:///"+tmpDB)

	resources := []db.Resource{
		{
			ID:          "/subscriptions/sub-1/resourceGroups/rg-app/providers/Microsoft.Compute/virtualMachines/vm-1",
			Name:        "vm-1",
			Type:        "VirtualMachine",
			Region:      "eastus",
			Provider:    "azure",
			SKU:         "Standard_D2s_v3",
			Active:      true,
			LastSeen:    time.Now().UTC(),
			Tags:        map[string]*string{"_reaper_edges": strPtr("disk-1")},
		},
		{
			ID:       "i-0abc123",
			Name:     "aws-web",
			Type:     "EC2Instance",
			Region:   "us-east-1",
			Provider: "aws",
			SKU:      "t3.micro",
			Active:   true,
			LastSeen: time.Now().UTC(),
		},
	}

	if err := db.UpsertResources(resources); err != nil {
		t.Fatalf("UpsertResources failed: %v", err)
	}

	elements, err := buildTopologyFromDB()
	if err != nil {
		t.Fatalf("buildTopologyFromDB failed: %v", err)
	}

	hasID := map[string]bool{}
	hasDepEdge := false
	for _, el := range elements {
		hasID[el.Data.ID] = true
		if el.Data.Kind == "edge" && el.Data.Target == "disk-1" {
			hasDepEdge = true
		}
	}

	for _, expected := range []string{"azure_cloud", "aws_cloud", "rg-rg-app", "i-0abc123"} {
		if !hasID[expected] {
			t.Errorf("expected topology node %q in elements", expected)
		}
	}
	if !hasDepEdge {
		t.Errorf("expected _reaper_edges dependency edge targeting disk-1")
	}
}
