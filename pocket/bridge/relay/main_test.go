package main

import (
	"crypto/tls"
	"encoding/json"
	"encoding/pem"
	"fmt"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"pocketbridge/kit"
	"testing"
)

func TestMigration(t *testing.T) {
	dir := t.TempDir()
	c, _, _, e := kit.New("8.8.8.8", 8443)
	if e != nil {
		t.Fatal(e)
	}
	newBody, _ := json.Marshal(c)
	pub := []byte(c.Text())
	must := func(body []byte, kind string) {
		t.Helper()
		res, mode, e := plan(dir, body)
		if kind == "" {
			if e == nil {
				t.Fatal("accepted bad plan", mode)
			}
			return
		}
		if mode != kind || e != nil || res.SendSHA != c.SendSHA || res.ReadSHA != c.ReadSHA || res.Fingerprint() != c.Fingerprint() || res.Key != c.Key || res.Cert != c.Cert || res.Address() != c.Address() {
			t.Fatal("failed", kind, e)
		}
	}
	put := func(file, content string) {
		path := filepath.Join(dir, file)
		if e := os.MkdirAll(filepath.Dir(path), 0700); e != nil {
			t.Fatal(e)
		}
		if e := os.WriteFile(path, []byte(content), 0600); e != nil {
			t.Fatal(e)
		}
	}
	must(pub, "")
	must(newBody, "new")
	put("/etc/pocketbridge/relay.env", fmt.Sprintf("RELAY_IP=%s\nSEND_SHA=%s\nREAD_SHA=%s\n", c.IP, c.SendSHA, c.ReadSHA))
	must(pub, "")
	put("/etc/pocketbridge/port", "8443\n")
	put("/etc/pocketbridge/ca.pem", string(pem.EncodeToMemory(&pem.Block{Type: "CERTIFICATE", Bytes: c.Root})))
	put("/etc/nginx/pocketbridge-tls/tls.crt", c.Cert)
	put("/etc/nginx/pocketbridge-tls/tls.key", c.Key)
	must(pub, "")
	put(dbPath, "db")
	must(pub, "migrate")
	other := c.Profile
	other.Port = 10443
	must([]byte(other.Text()), "")
	wrong, _, _, e := kit.New(c.IP, c.Port)
	if e != nil {
		t.Fatal(e)
	}
	must([]byte(wrong.Text()), "")
	fail := c
	fail.SendSHA = wrong.SendSHA
	b, _ := json.Marshal(fail)
	must(b, "")
	put(conf, string(newBody))
	must(pub, "update")
	must(newBody, "update")
	if e = os.Remove(filepath.Join(dir, dbPath)); e != nil {
		t.Fatal(e)
	}
	must(pub, "")
	must(newBody, "")
	put("/etc/pocketbridge/.initial-setup", "")
	must(newBody, "update")
	must(pub, "")
}
func TestTLSAndExpiry(t *testing.T) {
	c, _, _, e := kit.New("8.8.8.8", 8443)
	if e != nil {
		t.Fatal(e)
	}
	pair, e := c.Validate()
	if e != nil {
		t.Fatal(e)
	}
	r, e := database(filepath.Join(t.TempDir(), "inbox.sqlite"), c)
	if e != nil {
		t.Fatal(e)
	}
	defer r.db.Close()
	s := httptest.NewUnstartedServer(r)
	s.TLS = &tls.Config{Certificates: []tls.Certificate{pair}, MinVersion: tls.VersionTLS12, MaxVersion: tls.VersionTLS12}
	s.StartTLS()
	defer s.Close()
	addr := s.Listener.Addr().String()
	if _, e := kit.Check(c.Profile, addr); e != nil {
		t.Fatal(e)
	}
	wrong := c.Profile
	wrong.IP = "1.1.1.1"
	if _, e := kit.Check(wrong, addr); e == nil {
		t.Fatal("accepted wrong IP")
	}
	if _, e = r.db.Exec("INSERT INTO events VALUES(1,'old','old',0);UPDATE stream SET high=1;"); e != nil {
		t.Fatal(e)
	}
	if code, _, e := r.push("new", "box"); e != nil || code != http.StatusCreated {
		t.Fatal(code, e)
	}
	for i, code := range []int{200, 409} {
		if got, _, e := r.push("new", []string{"box", "different"}[i]); got != code || e != nil {
			t.Fatal(got, e)
		}
	}
	_, data, e := r.pull("after=0")
	if e != nil {
		t.Fatal(e)
	}
	out := data.(response)
	if out.Floor != 1 || len(out.Items) != 1 || out.Items[0].Seq != 2 {
		t.Fatal("expiry or sequence error")
	}
}
func TestPreserveDamagedInbox(t *testing.T) {
	for _, data := range []string{"", "corrupted"} {
		path := filepath.Join(t.TempDir(), "inbox.sqlite")
		if e := os.WriteFile(path, []byte(data), 0600); e != nil {
			t.Fatal(e)
		}
		if _, e := database(path, kit.Config{}); e == nil {
			t.Fatal("damaged database was accepted")
		}
		after, e := os.ReadFile(path)
		if e != nil || string(after) != data {
			t.Fatal("original contents changed", e)
		}
	}
}

// Optional integration test with the unmodified Python 0.2 provisioning code.
// tests/old_setup.py constructs a disposable filesystem and drives this test.
func TestRealLegacyFiles(t *testing.T) {
	path := os.Getenv("PB_LEGACY_FIXTURE")
	if path == "" {
		t.Skip("optional old_setup.py test")
	}
	b, e := os.ReadFile(filepath.Join(path, "ready/relay.txt"))
	if e != nil {
		t.Fatal(e)
	}
	c, mode, e := plan(path, b)
	if e != nil || mode != "migrate" || string(b) != c.Profile.Text() {
		t.Fatal(mode, e)
	}
	body, e := json.Marshal(c)
	if e != nil {
		t.Fatal(e)
	}
	if e := os.WriteFile(filepath.Join(path, "converted.json"), body, 0600); e != nil {
		t.Fatal(e)
	}
}
