package main

import (
	"bytes"
	"crypto/ecdsa"
	"crypto/elliptic"
	"crypto/rand"
	"crypto/tls"
	"crypto/x509"
	"crypto/x509/pkix"
	"encoding/base64"
	"fmt"
	"io"
	"log"
	"math/big"
	"net"
	"net/http"
	"net/http/httptest"
	"net/netip"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

func ok(t *testing.T, e error) {
	t.Helper()
	if e != nil {
		t.Fatal(e)
	}
}
func fixture(t *testing.T) (Profile, tls.Certificate) {
	t.Helper()
	ip := "8.8.8.8" // Certificate identity only. All network tests use a loopback socket.
	now := time.Now()
	k, e := ecdsa.GenerateKey(elliptic.P256(), rand.Reader)
	ok(t, e)
	leafKey, e := ecdsa.GenerateKey(elliptic.P256(), rand.Reader)
	ok(t, e)
	root := &x509.Certificate{Subject: pkix.Name{CommonName: "Pocket Bridge " + ip}, SerialNumber: big.NewInt(5), BasicConstraintsValid: true, IsCA: true, MaxPathLenZero: true, KeyUsage: x509.KeyUsageCertSign, NotBefore: now.Add(-time.Hour), NotAfter: now.Add(time.Hour)}
	der, e := x509.CreateCertificate(rand.Reader, root, root, &k.PublicKey, k)
	ok(t, e)
	root, e = x509.ParseCertificate(der)
	ok(t, e)
	leaf := &x509.Certificate{Subject: pkix.Name{CommonName: ip}, SerialNumber: big.NewInt(6), IPAddresses: []net.IP{net.ParseIP(ip)}, KeyUsage: x509.KeyUsageDigitalSignature, ExtKeyUsage: []x509.ExtKeyUsage{x509.ExtKeyUsageServerAuth}, NotBefore: now.Add(-time.Hour), NotAfter: now.Add(time.Hour)}
	server, e := x509.CreateCertificate(rand.Reader, leaf, root, &leafKey.PublicKey, k)
	ok(t, e)
	return Profile{ip, 8443, der}, tls.Certificate{Certificate: [][]byte{server}, PrivateKey: leafKey}
}

func serveTest(t *testing.T, p Profile, cert tls.Certificate) {
	t.Helper()
	for _, which := range []string{"pass", "redirect", "fail", "alien"} {
		t.Run(which, func(t *testing.T) {
			s := httptest.NewUnstartedServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
				if r.TLS.Version != tls.VersionTLS12 || r.Header.Get("Authorization") != "" || r.Header.Get("Cookie") != "" || r.URL.String() != "/health" || r.Method != "GET" || r.Host != p.Address() {
					t.Error("Unexpected HTTP request")
				}
				switch which {
				case "redirect":
					http.Redirect(w, r, "/bad", 302)
				case "fail":
					fmt.Fprint(w, `{"ok":false}`)
				default:
					fmt.Fprint(w, `{"ok":true}`)
				}
			}))
			s.Config.ErrorLog = log.New(io.Discard, "", 0)
			s.TLS = &tls.Config{Certificates: []tls.Certificate{cert}, MinVersion: tls.VersionTLS12}
			s.StartTLS()
			defer s.Close()
			candidate := p
			if which == "alien" {
				candidate, _ = fixture(t)
			}
			_, err := checkAt(candidate, s.Listener.Addr().String())
			if (err == nil) != (which == "pass") {
				t.Fatal(which, err)
			}
		})
	}
}
func TestTLS(t *testing.T) {
	p, cert := fixture(t)
	serveTest(t, p, cert)
}
func TestOptionalLegacy(t *testing.T) {
	d := os.Getenv("LUMIA_DISPOSABLE_FIXTURE")
	if d == "" {
		t.Skip("No optional disposable legacy fixture")
	}
	p, e := load(filepath.Join(d, "relay.txt"))
	ok(t, e)
	cert, e := tls.LoadX509KeyPair(filepath.Join(d, "server.crt"), filepath.Join(d, "server.key"))
	ok(t, e)
	serveTest(t, p, cert)
}
func TestExportAndProfile(t *testing.T) {
	p, _ := fixture(t)
	dir := t.TempDir()
	put := func(name string, b []byte) { ok(t, os.WriteFile(filepath.Join(dir, name), b, 0600)) }
	raw := "PB1\r\n" + p.IP + "\r\n8443\r\n" + base64.StdEncoding.EncodeToString(p.Root) + "\r\n"
	put("relay.txt", []byte(raw))
	read := func(want bool) {
		t.Helper()
		v, e := load(filepath.Join(dir, "relay.txt"))
		if want != (e == nil) || want && !bytes.Equal(v.Root, p.Root) {
			t.Fatalf("expected %t, got %v", want, e)
		}
	}
	read(true)
	put("details.txt", []byte("Endpoint https://"+p.Address()+"/health\nRoot SHA-256 "+p.Fingerprint()+"\n"))
	read(true)
	ok(t, export(dir, p.Root))
	ok(t, export(dir, p.Root))
	read(true)
	put("details.txt", []byte("unexpected"))
	read(false)
	ok(t, os.Remove(filepath.Join(dir, "details.txt")))
	put(certName, []byte("unrelated"))
	read(false)
	if e := export(dir, p.Root); e == nil {
		t.Fatal("Overwrote a different certificate")
	}
	b, e := os.ReadFile(filepath.Join(dir, certName))
	ok(t, e)
	if string(b) != "unrelated" {
		t.Fatal("existing file modified")
	}
	for _, v := range []string{strings.Replace(raw, p.IP, "127.0.0.1", 1), strings.Replace(raw, p.IP, "10.0.0.55", 1), strings.Replace(raw, p.IP, "8.8.4.4", 1), strings.Replace(raw, "8443", "8008", 1), "bad", raw + "extra"} {
		if _, e := Parse(v); e == nil {
			t.Fatal("invalid profile accepted")
		}
	}
}
func TestPrivateTransfer(t *testing.T) {
	now := time.Now()
	h := &handler{host: "192.168.1.44:8787", route: "/850200.cer", subnet: netip.MustParsePrefix("192.168.1.0/24"), cert: []byte("onlypublicder"), deadline: now.Add(lifetime)}
	check := func(m, route, host, client string, status int) {
		t.Helper()
		rr := httptest.NewRecorder()
		req := httptest.NewRequest(m, route, nil)
		req.RemoteAddr = client + ":60021"
		req.Host = host
		h.ServeHTTP(rr, req)
		if rr.Code != status {
			t.Fatalf("expected %d, got %d", status, rr.Code)
		}
		if status == 200 {
			if rr.Header().Get("Content-Type") != "application/x-x509-ca-cert" {
				t.Fatal("Wrong MIME type")
			}
			if m == "GET" && !bytes.Equal(rr.Body.Bytes(), h.cert) {
				t.Fatal("Wrong response")
			}
			if m == "HEAD" && rr.Body.Len() != 0 {
				t.Fatal("Unexpected HEAD body")
			}
		} else if bytes.Contains(rr.Body.Bytes(), h.cert) {
			t.Fatal("Unexpected response")
		}
	}
	const client = "192.168.1.145"
	for _, route := range []string{"/", "/relay.txt", "/details.txt", "/850200.cer?query", "/850201.cer", "/../850200.cer"} {
		check("GET", route, h.host, client, 404)
	}
	check("GET", h.route, h.host, "192.168.2.1", 404)
	check("GET", h.route, h.host, "8.8.8.8", 404)
	check("GET", h.route, "unknown", client, 404)
	check("POST", h.route, h.host, client, 404)
	h.deadline = now.Add(-time.Second)
	check("GET", h.route, h.host, client, 404)
	h.deadline = now.Add(lifetime)
	check("HEAD", h.route, h.host, client, 200)
	for i := 0; i < 4; i++ {
		check("GET", h.route, h.host, client, 200)
	}
	check("GET", h.route, h.host, client, 404)
}
