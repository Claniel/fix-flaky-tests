// Package shop is a tiny shop, just enough code to have something to test.
package shop

import (
	"bufio"
	"fmt"
	"math/rand"
	"net"
	"os"
	"strings"
	"sync/atomic"
	"syscall"
	"time"
)

var (
	discount = 10
	accounts = map[string][]string{}
)

func price(amount int) int { return amount * (100 - discount) / 100 }

func register(name string) { accounts[name] = []string{} }

// total gives ten percent off for six or more pieces.
func total(quantity int) int {
	if quantity >= 6 {
		return quantity * 9
	}
	return quantity * 10
}

func randomQuantity() int { return 1 + rand.Intn(10) }

func labels(product string) map[string]bool {
	out := map[string]bool{}
	for _, word := range strings.Fields(product) {
		if word == strings.ToLower(word) {
			out[word] = true
		}
	}
	return out
}

// region timezone
func receiptDate(t time.Time) string { return t.Local().Format("2006-01-02") }

// endregion

func receiptDateUTC(t time.Time) string { return t.UTC().Format("2006-01-02") }

func cpuTime() time.Duration {
	var u syscall.Rusage
	_ = syscall.Getrusage(syscall.RUSAGE_SELF, &u)
	return time.Duration(u.Utime.Nano() + u.Stime.Nano())
}

type thumbnail struct {
	ready atomic.Bool
	done  chan struct{}
}

// newThumbnail makes a picture in the background, which needs about 60 ms of CPU time.
func newThumbnail() *thumbnail {
	t := &thumbnail{done: make(chan struct{})}
	go func() {
		for start := cpuTime(); cpuTime()-start < 60*time.Millisecond; {
		}
		t.ready.Store(true)
		close(t.done)
	}()
	return t
}

func exportOrders(path string, count int) error {
	f, err := os.Create(path)
	if err != nil {
		return err
	}
	defer f.Close()
	for i := 0; i < count; i++ {
		fmt.Fprintln(f, i)
		time.Sleep(10 * time.Millisecond)
	}
	return nil
}

func countLines(path string) (int, error) {
	f, err := os.Open(path)
	if err != nil {
		return 0, err
	}
	defer f.Close()
	n := 0
	for s := bufio.NewScanner(f); s.Scan(); {
		n++
	}
	return n, nil
}

func serve(address string) (net.Listener, error) { return net.Listen("tcp", address) }
