package main

import (
	"context"
	"encoding/binary"
	"errors"
	"fmt"
	"io"
	"math/bits"
	"net"
	"regexp"
	"strconv"
	"strings"
	"time"
)

var validName = regexp.MustCompile("^[A-Za-z_][A-Za-z0-9_]{0,79}$")

type point struct {
	Name, Type string
	Register   int
}

func Schema() map[string]any {
	return map[string]any{"type": "object", "title": "ABB COMLI binary registers", "required": []string{"source_id", "host", "port", "points"}, "properties": map[string]any{"source_id": map[string]any{"type": "string"}, "host": map[string]any{"type": "string"}, "port": map[string]any{"type": "integer"}, "station": map[string]any{"type": "integer", "default": 1}, "binary_bit_order": map[string]any{"type": "string", "enum": []string{"msb_transparent", "reverse_each_byte"}, "default": "msb_transparent", "title": "Serial gateway binary data bit ordering"}, "timeout_ms": map[string]any{"type": "integer", "default": 2000}, "points": map[string]any{"type": "array", "minItems": 1, "maxItems": 64, "items": map[string]any{"type": "object", "required": []string{"name", "register", "type"}, "properties": map[string]any{"name": map[string]any{"type": "string"}, "register": map[string]any{"type": "integer"}, "type": map[string]any{"type": "string", "enum": []string{"UINT16", "INT16"}}}}}}}
}
func integer(v any, d, lo, hi int) (int, error) {
	if v == nil {
		return d, nil
	}
	n, e := strconv.Atoi(fmt.Sprint(v))
	if e != nil || n < lo || n > hi {
		return 0, errors.New("integer out of range")
	}
	return n, nil
}
func pointsConfig(cfg map[string]any) ([]point, error) {
	if value(cfg, "source_id") == "" {
		return nil, errors.New("source_id required")
	}
	raw, ok := cfg["points"].([]any)
	if !ok || len(raw) == 0 || len(raw) > 64 {
		return nil, errors.New("1..64 points required")
	}
	p := []point{}
	seen := map[string]bool{}
	for _, i := range raw {
		m, ok := i.(map[string]any)
		if !ok {
			return nil, errors.New("point object required")
		}
		n, t := value(m, "name"), strings.ToUpper(value(m, "type"))
		if !validName.MatchString(n) || seen[n] || n == "observed_at" || (t != "UINT16" && t != "INT16") || m["register"] == nil {
			return nil, errors.New("invalid point")
		}
		a, e := integer(m["register"], 0, 0, 3071)
		if e != nil {
			return nil, e
		}
		seen[n] = true
		p = append(p, point{n, t, a})
	}
	return p, nil
}
func xor(b []byte) byte {
	var x byte
	for _, v := range b {
		x ^= v
	}
	return x
}
func request(station int, stamp byte, p point) []byte {
	b := append([]byte{2}, []byte(fmt.Sprintf("%02X%c2%04X02", station, stamp, 0x4000+p.Register*16))...)
	b = append(b, 3)
	return append(b, xor(b[1:]))
}
func reply(r io.Reader, stamp byte, p point, reverse bool) (any, error) {
	b := make([]byte, 15)
	if _, e := io.ReadFull(r, b); e != nil {
		return nil, e
	}
	pref := fmt.Sprintf("00%c0%04X02", stamp, 0x4000+p.Register*16)
	if b[0] != 2 || string(b[1:11]) != pref || b[13] != 3 || xor(b[1:14]) != b[14] {
		return nil, errors.New("COMLI response frame mismatch")
	}
	v := []byte{b[11], b[12]}
	if reverse {
		v[0] = bits.Reverse8(v[0])
		v[1] = bits.Reverse8(v[1])
	}
	n := binary.BigEndian.Uint16(v)
	if p.Type == "INT16" {
		return int16(n), nil
	}
	return n, nil
}
func Collect(ctx context.Context, cfg map[string]any) (map[string]map[string]any, error) {
	p, e := pointsConfig(cfg)
	if e != nil {
		return nil, e
	}
	host := value(cfg, "host")
	if host == "" || cfg["port"] == nil {
		return nil, errors.New("host and configured TCP serial gateway port required")
	}
	port, e := integer(cfg["port"], 0, 1, 65535)
	if e != nil {
		return nil, e
	}
	station, e := integer(cfg["station"], 1, 1, 255)
	if e != nil {
		return nil, e
	}
	ms, e := integer(cfg["timeout_ms"], 2000, 100, 5000)
	if e != nil {
		return nil, e
	}
	mode := value(cfg, "binary_bit_order")
	if mode != "" && mode != "msb_transparent" && mode != "reverse_each_byte" {
		return nil, errors.New("invalid bit-order mode")
	}
	timeout := time.Duration(ms) * time.Millisecond
	c, e := (&net.Dialer{Timeout: timeout}).DialContext(ctx, "tcp", net.JoinHostPort(host, strconv.Itoa(port)))
	if e != nil {
		return nil, e
	}
	defer c.Close()
	stop := context.AfterFunc(ctx, func() { c.Close() })
	defer stop()
	data := map[string]any{}
	for i, x := range p {
		if e := ctx.Err(); e != nil {
			return nil, e
		}
		stamp := byte('0')
		if i > 0 {
			stamp = byte('1' + (i-1)%2)
		}
		d := time.Now().Add(timeout)
		if dl, ok := ctx.Deadline(); ok && dl.Before(d) {
			d = dl
		}
		if e = c.SetDeadline(d); e != nil {
			return nil, e
		}
		b := request(station, stamp, x)
		if n, e := c.Write(b); e != nil || n != len(b) {
			return nil, errors.New("request write failed")
		}
		v, e := reply(c, stamp, x, mode == "reverse_each_byte")
		if e != nil {
			return nil, e
		}
		data[x.Name] = v
	}
	data["observed_at"] = time.Now().UTC().Format(time.RFC3339Nano)
	return map[string]map[string]any{"plc": data}, nil
}
func Discover(ctx context.Context, cfg map[string]any) ([]Device, error) {
	if _, e := Collect(ctx, cfg); e != nil {
		return nil, e
	}
	return []Device{{ID: "plc", Name: value(cfg, "source_id"), Description: "Configured COMLI register values"}}, nil
}
