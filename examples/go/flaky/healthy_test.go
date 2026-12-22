package shop

import (
	"math/rand"
	"net"
	"path/filepath"
	"testing"
	"time"
)

// Tests that look suspicious but are fine. The scripts must leave them alone.

func TestHealthyRandomDataWhereAnyValueIsFine(t *testing.T) {
	quantity := 1 + rand.Intn(5)
	if got := total(quantity); got != quantity*10 {
		t.Fatalf("total(%d) = %d", quantity, got)
	}
}

func TestHealthyMapComparedAsMap(t *testing.T) {
	got := labels("Shirt new sale")
	if len(got) != 2 || !got["new"] || !got["sale"] {
		t.Fatalf("labels = %v", got)
	}
}

func TestHealthyUTC(t *testing.T) {
	if got := receiptDateUTC(time.Unix(1780356600, 0)); got != "2026-06-01" {
		t.Fatalf("receiptDateUTC = %s", got)
	}
}

func TestHealthyWait(t *testing.T) {
	thumbnail := newThumbnail()
	<-thumbnail.done
	if !thumbnail.ready.Load() {
		t.Fatal("thumbnail is not ready")
	}
}

func TestHealthyFreePort(t *testing.T) {
	server, err := serve("127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	defer server.Close()
	conn, err := net.Dial("tcp", server.Addr().String())
	if err != nil {
		t.Fatal(err)
	}
	conn.Close()
}

func TestHealthySubtests(t *testing.T) {
	for _, name := range []string{"one", "two words"} {
		t.Run(name, func(t *testing.T) {
			path := filepath.Join(t.TempDir(), "orders.csv")
			if err := exportOrders(path, 3); err != nil {
				t.Fatal(err)
			}
			if n, err := countLines(path); err != nil || n != 3 {
				t.Fatalf("%d lines, error %v", n, err)
			}
		})
	}
}
