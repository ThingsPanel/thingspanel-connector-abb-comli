package main

import (
	"context"
	"io"
	"net"
	"testing"
	"time"
)

// D7 regression: disconnect and whole-group failure must not yield partial data.

func d7Cfg(port int, points []any) map[string]any {
	return map[string]any{"source_id": "fixture", "host": "127.0.0.1", "port": port,
		"timeout_ms": 500, "points": points}
}

func d7Points() []any {
	return []any{
		map[string]any{"name": "a", "type": "UINT16", "register": 1},
		map[string]any{"name": "b", "type": "INT16", "register": 2},
	}
}

// Server accepts then closes without replying: Collect must fail, no data.
func TestD7DisconnectNoReply(t *testing.T) {
	l, e := net.Listen("tcp", "127.0.0.1:0")
	if e != nil {
		t.Fatal(e)
	}
	defer l.Close()
	go func() {
		c, e := l.Accept()
		if e == nil {
			c.Close()
		}
	}()
	ctx, cancel := context.WithTimeout(context.Background(), 3*time.Second)
	defer cancel()
	v, e := Collect(ctx, d7Cfg(l.Addr().(*net.TCPAddr).Port, d7Points()))
	if e == nil || v != nil {
		t.Fatalf("disconnect accepted: v=%v err=%v", v, e)
	}
}

// First point succeeds, second disconnects mid-frame: whole group fails,
// the already-read first value must not be returned as partial success.
func TestD7WholeGroupFailureNoPartial(t *testing.T) {
	l, e := net.Listen("tcp", "127.0.0.1:0")
	if e != nil {
		t.Fatal(e)
	}
	defer l.Close()
	go func() {
		c, e := l.Accept()
		if e != nil {
			return
		}
		defer c.Close()
		req := make([]byte, 13)
		if _, e = io.ReadFull(c, req); e != nil {
			return
		}
		// Reply for register 1, stamp '0', value 42.
		c.Write(f("0000401002", 0, 42))
		if _, e = io.ReadFull(c, req); e != nil {
			return
		}
		// Partial frame then disconnect.
		c.Write([]byte{2, '0', '0'})
	}()
	ctx, cancel := context.WithTimeout(context.Background(), 3*time.Second)
	defer cancel()
	v, e := Collect(ctx, d7Cfg(l.Addr().(*net.TCPAddr).Port, d7Points()))
	if e == nil || v != nil {
		t.Fatalf("partial group accepted: v=%v err=%v", v, e)
	}
}

// Connection refused (gateway down): error, no data, Discover also fails.
func TestD7GatewayDown(t *testing.T) {
	l, e := net.Listen("tcp", "127.0.0.1:0")
	if e != nil {
		t.Fatal(e)
	}
	port := l.Addr().(*net.TCPAddr).Port
	l.Close()
	ctx, cancel := context.WithTimeout(context.Background(), 3*time.Second)
	defer cancel()
	if v, e := Collect(ctx, d7Cfg(port, d7Points())); e == nil || v != nil {
		t.Fatalf("down gateway accepted: v=%v err=%v", v, e)
	}
	if ds, e := Discover(ctx, d7Cfg(port, d7Points())); e == nil || ds != nil {
		t.Fatalf("discover on down gateway accepted: ds=%v err=%v", ds, e)
	}
}

// Context cancellation during a stalled reply returns promptly with error.
func TestD7ContextCancelStalled(t *testing.T) {
	l, e := net.Listen("tcp", "127.0.0.1:0")
	if e != nil {
		t.Fatal(e)
	}
	defer l.Close()
	go func() {
		c, e := l.Accept()
		if e != nil {
			return
		}
		defer c.Close()
		io.Copy(io.Discard, c)
	}()
	ctx, cancel := context.WithTimeout(context.Background(), 300*time.Millisecond)
	defer cancel()
	start := time.Now()
	v, e := Collect(ctx, d7Cfg(l.Addr().(*net.TCPAddr).Port, d7Points()))
	if e == nil || v != nil {
		t.Fatalf("stalled reply accepted: v=%v err=%v", v, e)
	}
	if time.Since(start) > 2*time.Second {
		t.Fatalf("cancellation too slow: %v", time.Since(start))
	}
}
