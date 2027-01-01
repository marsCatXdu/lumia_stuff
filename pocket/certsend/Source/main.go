package main

import (
	"bufio"
	"bytes"
	"crypto/rand"
	"crypto/sha1" // Legacy Windows thumbprint display only. Trust uses verified TLS and SHA-256.
	"crypto/x509"
	"errors"
	"fmt"
	"io"
	"math/big"
	"net"
	"net/http"
	"net/netip"
	"os"
	"path/filepath"
	"sort"
	"strconv"
	"strings"
	"sync/atomic"
	"time"
)

const certName = "LumiaRoot.cer"
const lifetime = 3 * time.Minute

func small(path string, size int64) ([]byte, error) {
	info, err := os.Lstat(path)
	if err != nil {
		return nil, err
	}
	if !info.Mode().IsRegular() || info.Size() < 1 || info.Size() > size {
		return nil, fmt.Errorf("Unexpected type or size of %s.", filepath.Base(path))
	}
	f, err := os.Open(path)
	if err != nil {
		return nil, err
	}
	defer f.Close()
	b, err := io.ReadAll(io.LimitReader(f, size+1))
	if err != nil || int64(len(b)) != info.Size() {
		return nil, errors.New("Unable to read the complete file.")
	}
	return b, nil
}

func load(path string) (Profile, error) {
	var p Profile
	if !strings.EqualFold(filepath.Base(path), "relay.txt") {
		return p, errors.New("Select the trusted relay.txt used by the 925.")
	}
	b, e := small(path, 32768)
	if e != nil {
		return p, e
	}
	p, e = Parse(strings.TrimPrefix(string(b), "\ufeff"))
	if e != nil {
		return p, e
	}
	folder := filepath.Dir(path)
	// Compare local inputs if available. No discovery or reading of any credentials.
	if cert, e := small(filepath.Join(folder, certName), 8192); e == nil {
		if !bytes.Equal(cert, p.Root) {
			return p, errors.New("LumiaRoot.cer differs from relay.txt. Do not install it.")
		}
	} else if !os.IsNotExist(e) {
		return p, e
	}
	if detail, e := small(filepath.Join(folder, "details.txt"), 16384); e == nil {
		detailText := "\n" + strings.ReplaceAll(string(detail), "\r\n", "\n") + "\n"
		if !strings.Contains(detailText, "\nRoot SHA-256 "+p.Fingerprint()+"\n") || !strings.Contains(detailText, "\nEndpoint https://"+p.Address()+"/health\n") {
			return p, errors.New("The address or root differs from details.txt. Check your original profile.")
		}
	} else if !os.IsNotExist(e) {
		return p, e
	}
	return p, nil
}

func export(folder string, cert []byte) error {
	path := filepath.Join(folder, certName)
	f, e := os.OpenFile(path, os.O_WRONLY|os.O_CREATE|os.O_EXCL, 0600)
	if e == nil {
		n, err := f.Write(cert)
		closeErr := f.Close()
		if err != nil || closeErr != nil || n != len(cert) {
			return errors.New("Could not write the entire certificate. Do not use this copy.")
		}
	} else if !os.IsExist(e) {
		return e
	}
	b, e := small(path, 8192)
	if e != nil || !bytes.Equal(b, cert) {
		return errors.New("Output check failed. No existing certificate was overwritten.")
	}
	return nil
}

type adapter struct {
	name    string
	ip      netip.Addr
	network netip.Prefix
}

func choices() []adapter {
	var result []adapter
	interfaces, _ := net.Interfaces()
	for _, nic := range interfaces {
		if nic.Flags&net.FlagUp == 0 || nic.Flags&net.FlagLoopback != 0 {
			continue
		}
		addrs, _ := nic.Addrs()
		for _, addr := range addrs {
			prefix, err := netip.ParsePrefix(addr.String())
			if err != nil || !prefix.Addr().Is4() || !prefix.Addr().IsPrivate() || prefix.Bits() < 8 || prefix.Bits() > 30 {
				continue
			}
			result = append(result, adapter{nic.Name, prefix.Addr(), prefix.Masked()})
		}
	}
	sort.Slice(result, func(i, j int) bool { return result[i].ip.Less(result[j].ip) })
	return result
}

type handler struct {
	host, route string
	subnet      netip.Prefix
	cert        []byte
	deadline    time.Time
	count       atomic.Int32
}

func (h *handler) ServeHTTP(w http.ResponseWriter, r *http.Request) {
	remote, err := netip.ParseAddrPort(r.RemoteAddr)
	if err != nil || !remote.Addr().IsPrivate() || !h.subnet.Contains(remote.Addr()) || r.Host != h.host || r.RequestURI != h.route ||
		(r.Method != "GET" && r.Method != "HEAD") || !time.Now().Before(h.deadline) || h.count.Load() >= 4 {
		http.NotFound(w, r)
		return
	}
	if r.Method == "GET" && h.count.Add(1) > 4 {
		http.NotFound(w, r)
		return
	}
	w.Header().Set("Content-Type", "application/x-x509-ca-cert")
	w.Header().Set("Content-Disposition", `inline; filename="LumiaRoot.cer"`)
	w.Header().Set("Cache-Control", "no-store")
	w.Header().Set("Content-Length", strconv.Itoa(len(h.cert)))
	w.Header().Set("Connection", "close")
	if r.Method == "GET" {
		_, e := w.Write(h.cert)
		if e == nil {
			fmt.Println("Certificate sent. Match the thumbprint on the phone before installing.")
		}
	}
}

func serve(a adapter, cert []byte) error {
	if !a.ip.Is4() || !a.ip.IsPrivate() || !a.network.Contains(a.ip) {
		return errors.New("Choose a private IPv4 adapter.")
	}
	n, e := rand.Int(rand.Reader, big.NewInt(900000))
	if e != nil {
		return e
	}
	ln, e := net.Listen("tcp4", net.JoinHostPort(a.ip.String(), "8787"))
	if e != nil {
		return e
	}
	defer ln.Close()
	h := &handler{host: ln.Addr().String(), route: fmt.Sprintf("/%06d.cer", 100000+n.Int64()), subnet: a.network, cert: cert, deadline: time.Now().Add(lifetime)}
	srv := &http.Server{Handler: h, ReadHeaderTimeout: 4 * time.Second, ReadTimeout: 5 * time.Second, WriteTimeout: 5 * time.Second, IdleTimeout: 3 * time.Second, MaxHeaderBytes: 4096}
	defer srv.Close()
	srv.SetKeepAlivesEnabled(false)
	end := time.AfterFunc(lifetime, func() { ln.Close() })
	defer end.Stop()
	fmt.Println("\nOn the 1020, open Internet Explorer and type the full address including http.")
	fmt.Printf("\n    http://%s%s\n\n", h.host, h.route)
	fmt.Println("Compare the phone's fingerprint with the PC before tapping Install.")
	fmt.Println("If you cannot compare it, cancel and use USB. Installation changes phone-wide trust.")
	fmt.Println("Only the public certificate is available, for 3 minutes. Ctrl+C stops this now.")
	fmt.Println("If prompted by Windows, allow only private networks on your own LAN.")
	e = srv.Serve(ln)
	if errors.Is(e, net.ErrClosed) || errors.Is(e, http.ErrServerClosed) {
		fmt.Println("Transfer window closed.")
		return nil
	}
	return e
}

type console struct{ *bufio.Scanner }

func (c console) ask(s string) string {
	fmt.Print(s)
	if c.Scan() {
		return strings.TrimSpace(c.Text())
	}
	return ""
}
func run(c console, args []string) error {
	fmt.Println("POCKET BRIDGE    /    Lumia certificate transfer    /    1.0")
	fmt.Println("Use the trusted 925 profile. No pairing code, password or private key is needed.")
	var path string
	switch len(args) {
	case 0:
		path = strings.Trim(c.ask("\nDrop the original relay.txt here or paste its full path, then press Enter.\n> "), "\"")
	case 1:
		path = args[0]
	default:
		return errors.New("Select just one relay.txt file.")
	}
	if path == "" {
		return nil
	}
	path, err := filepath.Abs(path)
	if err != nil {
		return err
	}
	p, err := load(path)
	if err != nil {
		return err
	}
	root, err := x509.ParseCertificate(p.Root)
	if err != nil {
		return err
	}
	fmt.Println("\nRelay        ", p.Address())
	fmt.Println("Issuer       ", root.Subject.CommonName)
	fmt.Println("SHA-256      ", p.Fingerprint())
	fmt.Printf("Thumbprint    %X  (SHA-1)\n", sha1.Sum(p.Root))
	fmt.Println("Check the address and SHA-256 against your trusted 925 setup.")
	if !strings.EqualFold(c.ask("If they match, type Y to test HTTPS. Enter cancels.  "), "Y") {
		return nil
	}
	expiry, err := checkAt(p, p.Address())
	if err != nil {
		return err
	}
	fmt.Println("\nPASS    TLS 1.2, IP address, root and relay health verified.")
	fmt.Println("Server certificate expires", expiry, "UTC. Check the phone date and time.")
	fmt.Println("\nU    Save or verify LumiaRoot.cer beside relay.txt for USB transfer.")
	fmt.Println("W    Serve this public certificate to Internet Explorer on your own Wi-Fi.")
	switch strings.ToUpper(c.ask("Choose U or W. Enter cancels.  ")) {
	case "U":
		folder := filepath.Dir(path)
		if e := export(folder, p.Root); e != nil {
			return e
		}
		fmt.Println("\nVerified", filepath.Join(folder, certName))
		fmt.Println("Copy that file by USB to the phone. Open it there and confirm Install.")
		fmt.Println("This affects all apps on the phone. Leave the PC trust store unchanged.")
	case "W":
		adapters := choices()
		if len(adapters) == 0 {
			return errors.New("Cannot find a private LAN address. Use the USB option.")
		}
		fmt.Println("\nConnect both devices to your own trusted network. Avoid public or shared Wi-Fi.")
		for i, a := range adapters {
			fmt.Printf("%d    %-16s %s\n", i+1, a.ip, a.name)
		}
		choice, e := strconv.Atoi(c.ask("Enter the PC adapter number on the same LAN as the phone. Enter cancels.  "))
		if e != nil || choice < 1 || choice > len(adapters) {
			return nil
		}
		return serve(adapters[choice-1], p.Root)
	}
	return nil
}
func main() {
	c := console{bufio.NewScanner(os.Stdin)}
	if err := run(c, os.Args[1:]); err != nil {
		fmt.Println("\nSTOP   ", err)
		fmt.Println("Do not install any certificate until this is resolved.")
	}
	c.ask("\nPress Enter to close.")
}
