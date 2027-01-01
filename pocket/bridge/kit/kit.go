// Public profile and server configuration shared by the installer and relay.
package kit

import (
	"context"
	"crypto/rand"
	"crypto/rsa"
	"crypto/sha256"
	"crypto/tls"
	"crypto/x509"
	"crypto/x509/pkix"
	"encoding/base64"
	"encoding/hex"
	"encoding/json"
	"encoding/pem"
	"errors"
	"fmt"
	"hash/crc32"
	"io"
	"math/big"
	"net"
	"net/http"
	"net/netip"
	"regexp"
	"strconv"
	"strings"
	"time"
)

type Profile struct {
	IP   string
	Port int
	Root []byte
}
type Config struct {
	Profile
	SendSHA, ReadSHA string
	Cert, Key        string
}

func Hash(b []byte) string            { s := sha256.Sum256(b); return hex.EncodeToString(s[:]) }
func (p Profile) Fingerprint() string { return strings.ToUpper(Hash(p.Root)) }
func (p Profile) Address() string     { return net.JoinHostPort(p.IP, strconv.Itoa(p.Port)) }
func (p Profile) Text() string {
	return "PB1\n" + p.IP + "\n" + strconv.Itoa(p.Port) + "\n" + base64.StdEncoding.EncodeToString(p.Root) + "\n"
}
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
	pool := x509.NewCertPool()
	pool.AddCert(root)
	return pool, nil
}

var digest = regexp.MustCompile("^[a-f0-9]{64}$")

func (c Config) Validate() (tls.Certificate, error) {
	var zero tls.Certificate
	if e := Valid(c.IP, c.Port); e != nil {
		return zero, e
	}
	if !digest.MatchString(c.SendSHA) || !digest.MatchString(c.ReadSHA) || c.SendSHA == c.ReadSHA {
		return zero, errors.New("Invalid relay credential hashes.")
	}
	roots, e := c.pool()
	if e != nil {
		return zero, e
	}
	pair, e := tls.X509KeyPair([]byte(c.Cert), []byte(c.Key))
	if e != nil {
		return zero, errors.New("The server certificate and key do not match.")
	}
	leaf, e := x509.ParseCertificate(pair.Certificate[0])
	if e != nil {
		return zero, e
	}
	if _, e = leaf.Verify(x509.VerifyOptions{DNSName: c.IP, Roots: roots}); e != nil {
		return zero, errors.New("Server certificate invalid for this IP, clock or root. No change made.")
	}
	return pair, nil
}
func token(n int) (string, error) {
	b := make([]byte, n)
	_, e := rand.Read(b)
	return hex.EncodeToString(b), e
}
func New(ip string, port int) (c Config, android, wp string, err error) {
	if err = Valid(ip, port); err != nil {
		return
	}
	c.IP = ip
	c.Port = port
	var s, r, k string
	if s, err = token(16); err != nil {
		return
	}
	if r, err = token(16); err != nil {
		return
	}
	if k, err = token(16); err != nil {
		return
	}
	code := func(role, t string) string {
		b := role + "/" + ip + "/" + t + "/" + k
		return fmt.Sprintf("%s/%08x", b, crc32.ChecksumIEEE([]byte(b)))
	}
	android = code("a", s)
	wp = code("w", r)
	c.SendSHA = Hash([]byte(s))
	c.ReadSHA = Hash([]byte(r))
	// Only the public root leaves this function. The CA signs a single leaf.
	ca, err := rsa.GenerateKey(rand.Reader, 3072)
	if err != nil {
		return
	}
	key, err := rsa.GenerateKey(rand.Reader, 2048)
	if err != nil {
		return
	}
	now := time.Now().UTC()
	serial := func() *big.Int { return new(big.Int).SetBytes([]byte(rand.Text()[:18])) }
	root := &x509.Certificate{SerialNumber: serial(), Subject: pkix.Name{CommonName: "Pocket Bridge " + ip}, NotBefore: now.Add(-24 * time.Hour), NotAfter: now.AddDate(1, 1, 0), IsCA: true, BasicConstraintsValid: true, MaxPathLenZero: true, KeyUsage: x509.KeyUsageCertSign | x509.KeyUsageCRLSign}
	c.Root, err = x509.CreateCertificate(rand.Reader, root, root, &ca.PublicKey, ca)
	if err != nil {
		return
	}
	parent, err := x509.ParseCertificate(c.Root)
	if err != nil {
		return
	}
	leaf := &x509.Certificate{SerialNumber: serial(), Subject: pkix.Name{CommonName: ip}, IPAddresses: []net.IP{net.ParseIP(ip).To4()}, NotBefore: root.NotBefore, NotAfter: now.AddDate(1, 0, 0), BasicConstraintsValid: true, KeyUsage: x509.KeyUsageDigitalSignature | x509.KeyUsageKeyEncipherment, ExtKeyUsage: []x509.ExtKeyUsage{x509.ExtKeyUsageServerAuth}}
	der, err := x509.CreateCertificate(rand.Reader, leaf, parent, &key.PublicKey, ca)
	if err != nil {
		return
	}
	c.Cert = string(pem.EncodeToMemory(&pem.Block{Type: "CERTIFICATE", Bytes: der}))
	c.Key = string(pem.EncodeToMemory(&pem.Block{Type: "RSA PRIVATE KEY", Bytes: x509.MarshalPKCS1PrivateKey(key)}))
	_, err = c.Validate()
	return
}

// Check verifies the exact public root and IP, requires TLS 1.2, never
// follows redirects and sends no user credentials or notification data.
func Check(p Profile, address string) (string, error) {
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
	b, _ := io.ReadAll(io.LimitReader(resp.Body, 4096))
	var status struct{ OK bool }
	if resp.StatusCode != 200 || json.Unmarshal(b, &status) != nil || !status.OK {
		return "", fmt.Errorf("The relay did not pass /health (HTTP %d).", resp.StatusCode)
	}
	return resp.TLS.PeerCertificates[0].NotAfter.UTC().Format("2006-01-02"), nil
}
