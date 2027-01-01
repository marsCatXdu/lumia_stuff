package main

import (
	"archive/tar"
	"bytes"
	"compress/gzip"
	"encoding/json"
	"io"
	"os"
	"path/filepath"
	"pocketbridge/kit"
	"testing"
)

func TestKit(t *testing.T) {
	cfg, a, w, e := kit.New("8.8.8.8", 8443)
	if e != nil {
		t.Fatal(e)
	}
	stored, _ := json.Marshal(cfg)
	binary, e := unpack()
	if e != nil {
		t.Fatal(e)
	}
	p := cfg.Profile
	p.Port++
	if _, e := deploymentInput(p, string(stored)); e == nil {
		t.Fatal("wrong config")
	}
	for _, local := range []string{"", string(stored)} {
		payload, e := deploymentInput(cfg.Profile, local)
		if e != nil {
			t.Fatal(e)
		}
		if local == "" && string(payload) != cfg.Text() {
			t.Fatal("secret in public input")
		}
		if local != "" && !bytes.Equal(payload, stored) {
			t.Fatal("changed credentials")
		}
		if bytes.Contains(payload, []byte(a)) || bytes.Contains(payload, []byte(w)) {
			t.Fatal("phone pairing stored")
		}
		file := filepath.Join(t.TempDir(), "transfer with spaces.tar.gz")
		if e = exportArchive(file, payload); e != nil {
			t.Fatal(e)
		}
		if e = exportArchive(file, payload); e == nil {
			t.Fatal("archive overwritten")
		}
		f, e := os.Open(file)
		if e != nil {
			t.Fatal(e)
		}
		gz, e := gzip.NewReader(f)
		if e != nil {
			t.Fatal(e)
		}
		reader := tar.NewReader(gz)
		for i, name := range []string{"pocketbridge", "setup.input"} {
			header, e := reader.Next()
			if e != nil || header.Name != name || header.Mode != []int64{0700, 0600}[i] {
				t.Fatal("bad file", e)
			}
			body, e := io.ReadAll(reader)
			if e != nil || !bytes.Equal(body, [][]byte{binary, payload}[i]) {
				t.Fatal("wrong file", e)
			}
		}
		if _, e = reader.Next(); e != io.EOF {
			t.Fatal("extra file", e)
		}
		gz.Close()
		f.Close()
	}
}
