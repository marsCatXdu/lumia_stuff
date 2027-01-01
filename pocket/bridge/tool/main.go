// Private helper embedded in the Windows wizard. Input and output are
// base64 fields on inherited anonymous pipes, never command-line secrets.
package main

import (
	"bufio"
	"bytes"
	"compress/gzip"
	"crypto/rand"
	_ "embed"
	"encoding/base64"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"golang.org/x/crypto/ssh"
	"io"
	"net"
	"os"
	"pocketbridge/kit"
	"regexp"
	"strconv"
	"strings"
	"sync"
	"time"
)

//go:embed relay.gz
var server []byte

func reply(data ...string) {
	for _, v := range data {
		fmt.Println(base64.StdEncoding.EncodeToString([]byte(v)))
	}
}
func unpack() ([]byte, error) {
	r, e := gzip.NewReader(bytes.NewReader(server))
	if e != nil {
		return nil, e
	}
	defer r.Close()
	return io.ReadAll(r)
}
func connect(addr, user, pin, password, key, phrase string) (*ssh.Client, string, error) {
	var auth []ssh.AuthMethod
	var found string
	if pin != "" {
		if key != "" {
			f, e := os.ReadFile(key)
			if e != nil || len(f) > 1<<20 {
				return nil, "", errors.New("Cannot read this private key file.")
			}
			var sig ssh.Signer
			if phrase == "" {
				sig, e = ssh.ParsePrivateKey(f)
			} else {
				sig, e = ssh.ParsePrivateKeyWithPassphrase(f, []byte(phrase))
			}
			if e != nil {
				return nil, "", errors.New("Check the OpenSSH key format and passphrase.")
			}
			auth = []ssh.AuthMethod{ssh.PublicKeys(sig)}
		} else if password != "" {
			auth = []ssh.AuthMethod{ssh.Password(password)}
		} else {
			return nil, "", errors.New("Select an SSH key or enter the SSH password.")
		}
	}
	cfg := &ssh.ClientConfig{User: user, Auth: auth, HostKeyCallback: func(_ string, _ net.Addr, k ssh.PublicKey) error {
		found = ssh.FingerprintSHA256(k)
		if pin == "" || found != pin {
			return errors.New("Host fingerprint has not been verified.")
		}
		return nil
	}}
	conn, e := net.DialTimeout("tcp4", addr, 10*time.Second)
	if e != nil {
		return nil, "", errors.New("SSH could not connect. Check the SSH port, IP and provider firewall.")
	}
	conn.SetDeadline(time.Now().Add(20 * time.Second))
	c, ch, req, e := ssh.NewClientConn(conn, addr, cfg)
	if e != nil {
		conn.Close()
		if found != "" && pin == "" {
			return nil, found, nil
		}
		if found != "" && found != pin {
			return nil, "", errors.New("SSH host key changed. No credentials sent. Verify the server at the provider console.")
		}
		if found != "" {
			return nil, "", errors.New("SSH login was refused. Check the user, key or password.")
		}
		return nil, "", errors.New("SSH handshake failed. Verify the SSH port and server algorithms.")
	}
	conn.SetDeadline(time.Now().Add(4 * time.Minute))
	return ssh.NewClient(c, ch, req), found, nil
}

type buffer struct {
	mu sync.Mutex
	b  bytes.Buffer
}

func (b *buffer) Write(p []byte) (int, error) {
	b.mu.Lock()
	defer b.mu.Unlock()
	n := len(p)
	if b.b.Len() < 32768 {
		b.b.Write(p[:min(n, 32768-b.b.Len())])
	}
	return n, nil
}
func command(c *ssh.Client, cmd string, in []byte) (string, error) {
	s, e := c.NewSession()
	if e != nil {
		return "", e
	}
	defer s.Close()
	var out buffer
	s.Stdin = bytes.NewReader(in)
	s.Stdout = &out
	s.Stderr = &out
	e = s.Run(cmd)
	return strings.TrimSpace(out.b.String()), e
}
func deploy(c *ssh.Client, user, sudo, zone string, payload []byte) (string, error) {
	if !regexp.MustCompile("^[A-Za-z0-9_][a-zA-Z0-9_.-]{0,39}$").MatchString(zone) {
		return "", errors.New("Invalid firewall zone.")
	}
	if strings.ContainsAny(sudo, "\r\n") {
		return "", errors.New("Use a single-line sudo password.")
	}
	info, e := command(c, "uname -m", nil)
	if e != nil || info != "x86_64" {
		return "", errors.New("This build requires a 64-bit Intel or AMD Linux VPS (x86_64).")
	}
	exe, e := unpack()
	if e != nil {
		return "", e
	}
	id := make([]byte, 12)
	rand.Read(id)
	dir := ".pocketbridge-" + hex.EncodeToString(id)
	if _, e = command(c, "umask 077; mkdir "+dir, nil); e != nil {
		return "", errors.New("SSH could not create a private temporary folder.")
	}
	defer command(c, "rm -f "+dir+"/payload "+dir+"/relay; rmdir "+dir, nil)
	for _, item := range []struct {
		name string
		body []byte
	}{{"relay", exe}, {"payload", payload}} {
		dest := dir + "/" + item.name
		check, e := command(c, "umask 077; cat > "+dest+" && sha256sum "+dest, item.body)
		if e != nil || !strings.HasPrefix(check, kit.Hash(item.body)+" ") {
			return "", errors.New("Incomplete SSH transfer. The installer has not started.")
		}
	}
	prefix := ""
	var pass []byte
	if user != "root" {
		if sudo == "" {
			prefix = "sudo -n -- "
		} else {
			prefix = "sudo -k -S -p '' -- "
			pass = []byte(sudo + "\n")
		}
	}
	msg, e := command(c, "cd "+dir+" && chmod 700 relay && "+prefix+"./relay install payload "+zone, pass)
	if e != nil {
		if strings.Contains(msg, "sudo:") {
			return "", errors.New("sudo authorization failed. Enter your sudo password or use a privileged SSH login.")
		}
		if msg == "" {
			msg = "SSH session ended. Check the relay before retrying with the same profile."
		}
		return "", errors.New(msg)
	}
	if !strings.Contains(msg, "Pocket Bridge ready on TCP") {
		return "", errors.New("Could not confirm the final service status. Run Check again.")
	}
	return msg, nil
}
func handle(v []string) error {
	if len(v) < 1 {
		return errors.New("No action selected.")
	}
	switch v[0] {
	case "new":
		if len(v) != 3 {
			break
		}
		port, _ := strconv.Atoi(v[2])
		cfg, a, w, e := kit.New(v[1], port)
		if e != nil {
			return e
		}
		body, e := json.Marshal(cfg)
		if e != nil {
			return e
		}
		reply(cfg.Text(), string(body), a, w)
		return nil
	case "check", "validate":
		if len(v) != 2 {
			break
		}
		p, e := kit.Parse(v[1])
		if e != nil {
			return e
		}
		if v[0] == "validate" {
			reply(p.Fingerprint())
			return nil
		}
		date, e := kit.Check(p, p.Address())
		if e != nil {
			return e
		}
		reply(date)
		return nil
	case "export":
		if len(v) != 4 {
			break
		}
		p, e := kit.Parse(v[1])
		if e != nil {
			return e
		}
		payload, e := deploymentInput(p, v[2])
		if e != nil {
			return e
		}
		if e = exportArchive(v[3], payload); e != nil {
			return e
		}
		reply("saved")
		return nil
	case "probe", "apply":
		if len(v) < 4 {
			break
		}
		p, e := kit.Parse(v[1])
		if e != nil {
			return e
		}
		n, e := strconv.Atoi(v[2])
		if e != nil || n < 1 || n > 65535 || n == p.Port {
			return errors.New("Choose an SSH port different from the relay port.")
		}
		if !regexp.MustCompile("^[a-zA-Z_][a-zA-Z0-9_.-]{0,62}$").MatchString(v[3]) {
			return errors.New("Enter only your SSH username.")
		}
		addr := net.JoinHostPort(p.IP, strconv.Itoa(n))
		if v[0] == "probe" {
			_, key, e := connect(addr, v[3], "", "", "", "")
			if e != nil {
				return e
			}
			reply(key)
			return nil
		}
		if len(v) != 11 || v[4] == "" {
			break
		}
		payload, e := deploymentInput(p, v[10])
		if e != nil {
			return e
		}
		c, _, e := connect(addr, v[3], v[4], v[5], v[6], v[7])
		if e != nil {
			return e
		}
		defer c.Close()
		msg, e := deploy(c, v[3], v[8], v[9], payload)
		if e != nil {
			return e
		}
		reply(msg)
		return nil
	}
	return errors.New("Invalid wizard request.")
}
func main() {
	var args []string
	s := bufio.NewScanner(io.LimitReader(os.Stdin, 200000))
	for s.Scan() {
		a, e := base64.StdEncoding.DecodeString(strings.TrimPrefix(s.Text(), "\uFEFF"))
		if e != nil {
			os.Exit(1)
		}
		args = append(args, string(a))
	}
	if e := handle(args); e != nil {
		reply(e.Error())
		os.Exit(1)
	}
}
