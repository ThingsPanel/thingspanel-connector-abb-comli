package main

import (
	"bytes"
	"context"
	"io"
	"net"
	"testing"
	"time"
)

func f(s string, a, b byte) []byte {
	q := append([]byte{2}, []byte(s)...)
	q = append(q, a, b, 3)
	return append(q, xor(q[1:]))
}
func TestWire(t *testing.T) {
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
		b := make([]byte, 13)
		if _, e = io.ReadFull(c, b); e != nil || !bytes.Equal(b, []byte{2, '0', '1', '0', '2', '4', '0', '1', '0', '0', '2', 3, 7}) {
			return
		}
		r := f("0000401002", 0, 42)
		c.Write(r[:6])
		c.Write(r[6:])
	}()
	ctx, cancel := context.WithTimeout(context.Background(), 2*time.Second)
	defer cancel()
	cfg := map[string]any{"source_id": "fixture", "host": "127.0.0.1", "port": l.Addr().(*net.TCPAddr).Port, "points": []any{map[string]any{"name": "counter", "type": "UINT16", "register": 1}}}
	v, e := Collect(ctx, cfg)
	if e != nil || v["plc"]["counter"] != uint16(42) {
		t.Fatal(v, e)
	}
}
func TestVectors(t *testing.T) {
	p := point{"r", "UINT16", 110}
	q := request(1, '0', p)
	want := []byte{2, '0', '1', '0', '2', '4', '6', 'E', '0', '0', '2', 3, 0x75}
	if !bytes.Equal(q, want) {
		t.Fatalf("want %x got %x", want, q)
	}
	v, e := reply(bytes.NewReader(f("000046E002", 0xcc, 0x06)), '0', p, true)
	if e != nil || v != uint16(13152) {
		t.Fatal(v, e)
	}
	b := f("000046E002", 0, 42)
	b[14]++
	if _, e = reply(bytes.NewReader(b), '0', p, false); e == nil {
		t.Fatal("accepted bad BCC")
	}
}
