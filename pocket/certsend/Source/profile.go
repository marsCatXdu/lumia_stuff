// Reuse the Pocket Bridge public profile and TLS check. No setup or server secrets.
package main

import (
	"context"
	"crypto/sha256"
	"crypto/tls"
	"crypto/x509"
	"encoding/base64"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net"
	"net/http"
	"net/netip"
	"strconv"
	"strings"
	"time"
)

type Profile struct {
	IP   string
	Port int
	Root []byte
}

func Hash(b []byte) string            { s := sha256.Sum256(b); return hex.EncodeToString(s[:]) }
func (p Profile) Fingerprint() string { return strings.ToUpper(Hash(p.Root)) }
func (p Profile) Address() string     { return net.JoinHostPort(p.IP, strconv.Itoa(p.Port)) }
func Valid(ip string, port int) error {
	a, e := netip.ParseAddr(ip)
	if e != nil || !a.Is4() || !a.IsGlobalUnicast() || a.IsPrivate() || a.IsLoopback() {
		return errors.New("Enter a public IPv4 address without a port or https://.")
	}
	for _, r := range []string{"0.0.0.0/8", "100.64.0.0/10", "192.0.0.0/24", "192.0.2.0/24", "198.18.0.0/15", "198.51.100.0/24", "203.0.113.0/24", "240.0.0.0/4"} {
		if netip.MustParsePrefix(r).Contains(a) {
			return errors.New("Use the public IP assigned to your VPS.")
		}
	}
	if port < 1024 || port > 65535 || port == 8008 {
		return errors.New("Choose a relay port from 1024 to 65535, excluding 8008.")
	}
	return nil
}
func Parse(text string) (p Profile, err error) {
	l := strings.Split(strings.TrimSpace(strings.ReplaceAll(text, "\r\n", "\n")), "\n")
	if len(l) != 4 || l[0] != "PB1" {
		return p, errors.New("Select the four-line relay.txt file from Pocket Bridge.")
	}
	p.IP = l[1]
	p.Port, _ = strconv.Atoi(l[2])
	if e := Valid(p.IP, p.Port); e != nil {
		return p, e
	}
	p.Root, err = base64.StdEncoding.Strict().DecodeString(l[3])
	if err != nil || len(p.Root) > 8192 {
		return p, errors.New("Invalid public profile.")
	}
	_, err = p.pool()
	return
}
func (p Profile) pool() (*x509.CertPool, error) {
	root, e := x509.ParseCertificate(p.Root)
	if e != nil || !root.IsCA || !root.MaxPathLenZero || root.CheckSignatureFrom(root) != nil {
		return nil, errors.New("Invalid Pocket Bridge root certificate.")
	}
	if time.Now().After(root.NotAfter) || time.Now().Before(root.NotBefore) {
		return nil, errors.New("The profile certificate is outside its validity period. Check your PC clock.")
	}
	if root.Subject.CommonName != "Pocket Bridge "+p.IP || root.KeyUsage&x509.KeyUsageCertSign == 0 {
		return nil, errors.New("Root name or key usage does not match this Pocket Bridge profile.")
	}
	pool := x509.NewCertPool()
	pool.AddCert(root)
	return pool, nil
}

// Check verifies the exact public root and IP, requires TLS 1.2, never
// follows redirects and sends no user credentials or notification data.
func checkAt(p Profile, address string) (string, error) {
	pool, e := p.pool()
	if e != nil {
		return "", e
	}
	d := net.Dialer{Timeout: 6 * time.Second}
	tr := &http.Transport{TLSClientConfig: &tls.Config{ServerName: p.IP, RootCAs: pool, MinVersion: tls.VersionTLS12, MaxVersion: tls.VersionTLS12}, DisableKeepAlives: true, DialContext: func(ctx context.Context, _, _ string) (net.Conn, error) { return d.DialContext(ctx, "tcp4", address) }}
	cli := &http.Client{Transport: tr, Timeout: 10 * time.Second, CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }}
	resp, e := cli.Get("https://" + p.Address() + "/health")
	if e != nil {
		return "", fmt.Errorf("HTTPS check failed for %s. Check the certificate, IP and inbound TCP %d in the VPS firewall. %w", p.Address(), p.Port, e)
	}
	defer resp.Body.Close()
	if resp.TLS == nil || len(resp.TLS.VerifiedChains) == 0 || len(resp.TLS.VerifiedChains[0]) != 2 || resp.TLS.PeerCertificates[0].IsCA {
		return "", errors.New("Expected a separate server certificate directly signed by the Pocket Bridge root.")
	}
	b, e := io.ReadAll(io.LimitReader(resp.Body, 4097))
	if e != nil || len(b) > 4096 {
		return "", errors.New("Unexpected relay health reply.")
	}
	var status struct{ OK bool }
	if resp.StatusCode != 200 || json.Unmarshal(b, &status) != nil || !status.OK {
		return "", fmt.Errorf("The relay did not pass /health (HTTP %d).", resp.StatusCode)
	}
	return resp.TLS.PeerCertificates[0].NotAfter.UTC().Format("2006-01-02"), nil
}
