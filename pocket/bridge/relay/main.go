package main

import (
	"context"
	"crypto/tls"
	_ "embed"
	"encoding/json"
	"encoding/pem"
	"errors"
	"fmt"
	"io"
	"log"
	"net"
	"net/http"
	"os"
	"os/exec"
	"os/signal"
	"path/filepath"
	"pocketbridge/kit"
	"regexp"
	"strconv"
	"strings"
	"syscall"
	"time"
)

//go:embed install.sh
var installScript string

//go:embed pocketbridge.service
var service []byte

const bin = "/opt/pocketbridge/pocketbridge"
const dbPath = "/var/lib/pocketbridge/inbox.sqlite"
const conf = "/etc/pocketbridge/server.json"

func read(p string) ([]byte, error) {
	st, e := os.Lstat(p)
	if e != nil {
		return nil, e
	}
	if !st.Mode().IsRegular() || st.Size() > 65536 {
		return nil, errors.New("Unexpected input file or symlink.")
	}
	return os.ReadFile(p)
}
func decode(b []byte) (kit.Config, error) {
	var c kit.Config
	if json.Unmarshal(b, &c) != nil {
		return c, errors.New("Invalid server configuration.")
	}
	_, e := c.Validate()
	return c, e
}
func config(path string) (kit.Config, error) {
	b, e := read(path)
	if e != nil {
		return kit.Config{}, e
	}
	return decode(b)
}
func legacy(dir string) (c kit.Config, e error) {
	file := func(s string) string { return filepath.Join(dir, s) }
	var v [5][]byte
	for i, n := range []string{"etc/pocketbridge/relay.env", "etc/pocketbridge/port", "etc/pocketbridge/ca.pem", "etc/nginx/pocketbridge-tls/tls.crt", "etc/nginx/pocketbridge-tls/tls.key"} {
		if v[i], e = read(file(n)); e != nil {
			return c, errors.New("The existing 0.2 relay is incomplete. No changes made.")
		}
	}
	m := regexp.MustCompile("^RELAY_IP=([0-9.]+)\nSEND_SHA=([a-f0-9]{64})\nREAD_SHA=([a-f0-9]{64})\n?$").FindStringSubmatch(strings.ReplaceAll(string(v[0]), "\r\n", "\n"))
	root, _ := pem.Decode(v[2])
	if m == nil || root == nil {
		return c, errors.New("Unexpected 0.2 relay files. No changes made.")
	}
	c.IP = m[1]
	c.SendSHA = m[2]
	c.ReadSHA = m[3]
	c.Root = root.Bytes
	c.Port, _ = strconv.Atoi(strings.TrimSpace(string(v[1])))
	c.Cert = string(v[3])
	c.Key = string(v[4])
	_, e = c.Validate()
	return
}
func exists(path string) bool { _, e := os.Lstat(path); return !os.IsNotExist(e) }

// A public profile may only update an existing matching instance. A new
// config may only create a fresh instance or retry the same pairing.
func plan(dir string, b []byte) (c kit.Config, mode string, e error) {
	has := func(p string) bool { return exists(filepath.Join(dir, p)) }
	var p kit.Profile
	fresh := !strings.HasPrefix(string(b), "PB1")
	if fresh {
		c, e = decode(b)
		p = c.Profile
	} else {
		p, e = kit.Parse(string(b))
	}
	if e != nil {
		return
	}
	var old kit.Config
	switch {
	case has(conf):
		mode = "update"
		old, e = config(filepath.Join(dir, conf))
	case has("/etc/pocketbridge/relay.env"):
		mode = "migrate"
		old, e = legacy(dir)
	default:
		if !fresh {
			return c, "", errors.New("No existing installation matches this public profile. The original server credentials are required.")
		}
		if has(dbPath) || has(bin) || has("/etc/systemd/system/pocketbridge.service") || has("/etc/nginx/conf.d/pocketbridge.conf") || has("/etc/systemd/system/pocketbridge-https.service") {
			return c, "", errors.New("An unrecognized Pocket Bridge installation exists. Nothing was changed.")
		}
		return c, "new", nil
	}
	if e != nil {
		return
	}
	if p.Address() != old.Address() || p.Fingerprint() != old.Fingerprint() || (fresh && (old.SendSHA != c.SendSHA || old.ReadSHA != c.ReadSHA)) {
		return c, "", errors.New("The server has a different profile. Choose its original relay.txt. No data was replaced.")
	}
	if !has(dbPath) && !(mode == "update" && fresh && has("/etc/pocketbridge/.initial-setup")) {
		return c, "", errors.New("No existing inbox database. Restore it before upgrading.")
	}
	return old, mode, nil
}
func install(in, zone string) error {
	if os.Geteuid() != 0 {
		return errors.New("Installation needs root or sudo.")
	}
	if !regexp.MustCompile("^(auto|skip|[A-Za-z0-9_][A-Za-z0-9_.-]{0,39})$").MatchString(zone) {
		return errors.New("Invalid firewall zone.")
	}
	lock, e := os.OpenFile("/run/pocketbridge-install.lock", os.O_CREATE|os.O_RDWR, 0600)
	if e != nil {
		return e
	}
	defer lock.Close()
	if syscall.Flock(int(lock.Fd()), syscall.LOCK_EX|syscall.LOCK_NB) != nil {
		return errors.New("Another installation is running.")
	}
	b, e := read(in)
	if e != nil {
		return e
	}
	c, mode, e := plan("/", b)
	if e != nil {
		return e
	}
	d, e := os.MkdirTemp("/run", "pb-install-")
	if e != nil {
		return e
	}
	defer os.RemoveAll(d)
	cfg, _ := json.Marshal(c)
	if e = os.WriteFile(filepath.Join(d, "config"), cfg, 0600); e != nil {
		return e
	}
	if e = os.WriteFile(filepath.Join(d, "service"), service, 0600); e != nil {
		return e
	}
	// Run only the installer embedded in this executable. No external shell templates.
	cmd := exec.Command("/bin/bash", "-c", installScript, "pocketbridge", d, mode, strconv.Itoa(c.Port), zone, fmt.Sprintf("/proc/%d/exe", os.Getpid()))
	cmd.Env = []string{"PATH=/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL=C", "HOME=/root"}
	cmd.Stdout = os.Stdout
	cmd.Stderr = os.Stderr
	if cmd.Run() != nil {
		return errors.New("Installation did not finish. See the step above.")
	}
	return nil
}
func run(c kit.Config, path string) error {
	tlsCert, e := c.Validate()
	if e != nil {
		return e
	}
	ln, e := net.Listen("tcp4", fmt.Sprintf("0.0.0.0:%d", c.Port))
	if e != nil {
		return e
	}
	defer ln.Close()
	r, e := database(path, c)
	if e != nil {
		return e
	}
	defer r.db.Close()
	server := http.Server{Handler: r, TLSConfig: &tls.Config{Certificates: []tls.Certificate{tlsCert}, MinVersion: tls.VersionTLS12}, ReadHeaderTimeout: 8 * time.Second, ReadTimeout: 14 * time.Second, WriteTimeout: 16 * time.Second, IdleTimeout: 20 * time.Second, MaxHeaderBytes: 8192, ErrorLog: log.New(io.Discard, "", 0)}
	ctx, cancel := signal.NotifyContext(context.Background(), syscall.SIGTERM, os.Interrupt)
	defer cancel()
	done := make(chan struct{})
	go func() {
		t := time.NewTicker(time.Hour)
		defer t.Stop()
		for {
			select {
			case <-ctx.Done():
				x, stop := context.WithTimeout(context.Background(), 9*time.Second)
				defer stop()
				server.Shutdown(x)
				close(done)
				return
			case <-t.C:
				if r.sweep() != nil {
					log.Print("Storage cleanup failed.")
				}
			}
		}
	}()
	e = server.ServeTLS(ln, "", "")
	if e == http.ErrServerClosed {
		<-done
		return nil
	}
	return e
}
func main() {
	syscall.Umask(0077)
	args := os.Args[1:]
	var e error
	switch {
	case len(args) == 2 && args[0] == "preflight":
		var ln net.Listener
		ln, e = net.Listen("tcp4", "0.0.0.0:"+args[1])
		if e == nil {
			ln.Close()
		}
	case len(args) == 3 && args[0] == "install":
		e = install(args[1], args[2])
	case len(args) == 1 && args[0] == "check":
		var c kit.Config
		c, e = config(conf)
		if e == nil {
			var date string
			date, e = kit.Check(c.Profile, fmt.Sprintf("127.0.0.1:%d", c.Port))
			if e == nil {
				fmt.Println("Local TLS and storage OK. Certificate expires", date)
			}
		}
	case len(args) == 1 && args[0] == "serve" || len(args) == 3 && args[0] == "serve":
		cfg, path := filepath.Join(os.Getenv("CREDENTIALS_DIRECTORY"), "server.json"), dbPath
		if len(args) == 3 {
			cfg = args[1]
			path = args[2]
		}
		var c kit.Config
		c, e = config(cfg)
		if e == nil {
			e = run(c, path)
		}
	default:
		fmt.Println("Pocket Bridge 1.0 | install <server.json or relay.txt> <auto|skip|zone>   |   check   |   serve <server.json> <absolute-database-path>")
	}
	if e != nil {
		fmt.Fprintln(os.Stderr, "Pocket Bridge:", e)
		os.Exit(1)
	}
}
