package main

import (
	"bytes"
	"crypto/ed25519"
	"crypto/rand"
	"encoding/pem"
	"errors"
	"golang.org/x/crypto/ssh"
	"io"
	"net"
	"os"
	"path/filepath"
	"pocketbridge/kit"
	"strings"
	"sync/atomic"
	"testing"
	"time"
)

func TestSSH(t *testing.T) {
	// Exercise real SSH handshake, exec channels and transfer bytes. The fixture
	// recognizes the six expected commands. It never executes a shell.
	_, private, e := ed25519.GenerateKey(rand.Reader)
	if e != nil {
		t.Fatal(e)
	}
	signer, e := ssh.NewSignerFromKey(private)
	if e != nil {
		t.Fatal(e)
	}
	var logins atomic.Int32
	cfg := &ssh.ServerConfig{PasswordCallback: func(c ssh.ConnMetadata, pass []byte) (*ssh.Permissions, error) {
		logins.Add(1)
		if c.User() == "testuser" && string(pass) == "sample-login" {
			return nil, nil
		}
		return nil, errors.New("login")
	}}
	pub, clientKey, e := ed25519.GenerateKey(rand.Reader)
	if e != nil {
		t.Fatal(e)
	}
	permitted, e := ssh.NewPublicKey(pub)
	if e != nil {
		t.Fatal(e)
	}
	cfg.PublicKeyCallback = func(c ssh.ConnMetadata, k ssh.PublicKey) (*ssh.Permissions, error) {
		if c.User() == "testuser" && bytes.Equal(k.Marshal(), permitted.Marshal()) {
			return nil, nil
		}
		return nil, errors.New("unauthorized")
	}
	cfg.AddHostKey(signer)
	ln, e := net.Listen("tcp4", "127.0.0.1:0")
	if e != nil {
		t.Fatal(e)
	}
	defer ln.Close()
	addr := ln.Addr().String()
	serverBody, e := unpack()
	if e != nil {
		t.Fatal(e)
	}
	fixture := []byte("PB1\nparser fixture\n")
	var commands, uploads, cleaned, installs atomic.Int32
	var reject, corrupt atomic.Bool
	go func() {
		for {
			sock, e := ln.Accept()
			if e != nil {
				return
			}
			go func() {
				defer sock.Close()
				sock.SetDeadline(time.Now().Add(20 * time.Second))
				ss, chs, reqs, e := ssh.NewServerConn(sock, cfg)
				if e != nil {
					return
				}
				defer ss.Close()
				go ssh.DiscardRequests(reqs)
				for session := range chs {
					ch, reqs, e := session.Accept()
					if e != nil {
						return
					}
					req := <-reqs
					var msg struct{ Command string }
					if req == nil || req.Type != "exec" || ssh.Unmarshal(req.Payload, &msg) != nil {
						ch.Close()
						return
					}
					req.Reply(true, nil)
					command := msg.Command
					commands.Add(1)
					if strings.Contains(command, "sample-") {
						t.Error("A secret reached the command line")
					}
					data, e := io.ReadAll(ch)
					if e != nil {
						t.Error(e)
					}
					rc := uint32(0)
					answer := ""
					switch {
					case command == "uname -m":
						answer = "x86_64"
					case strings.HasPrefix(command, "umask 077; mkdir .pocketbridge-"):
					case strings.HasPrefix(command, "umask 077; cat > .pocketbridge-"):
						uploads.Add(1)
						if strings.HasSuffix(command, "/relay") {
							if !bytes.Equal(serverBody, data) {
								t.Error("incorrect relay upload")
							}
						} else if !strings.HasSuffix(command, "/payload") || !bytes.Equal(data, fixture) {
							t.Error("incorrect configuration")
						}
						answer = kit.Hash(data) + "  file"
						if corrupt.Load() {
							answer = "interrupted"
						}
					case strings.HasPrefix(command, "cd .pocketbridge-"):
						installs.Add(1)
						if !strings.HasSuffix(command, "sudo -k -S -p '' -- ./relay install payload skip") || string(data) != "sample-admin\n" {
							t.Error("wrong sudo input")
						}
						answer = "Pocket Bridge ready on TCP 8443 (migrate)."
						if reject.Load() {
							rc = 1
							answer = "The server has a different profile."
						}
					case strings.HasPrefix(command, "rm -f .pocketbridge-"):
						cleaned.Add(1)
					default:
						t.Error("unexpected command")
						rc = 1
					}
					io.WriteString(ch, answer+"\n")
					ch.SendRequest("exit-status", false, ssh.Marshal(struct{ Status uint32 }{rc}))
					ch.Close()
				}
			}()
		}
	}()
	_, pin, e := connect(addr, "testuser", "", "", "", "")
	if e != nil || pin != ssh.FingerprintSHA256(signer.PublicKey()) || logins.Load() != 0 {
		t.Fatal("probe used a login or returned wrong pin", e)
	}
	if _, _, e = connect(addr, "testuser", "wrong", "sample-login", "", ""); e == nil || logins.Load() != 0 {
		t.Fatal("accepted changed key", e)
	}
	file := filepath.Join(t.TempDir(), "key with spaces")
	block, e := ssh.MarshalPrivateKeyWithPassphrase(clientKey, "test", []byte("temporary sample"))
	if e != nil {
		t.Fatal(e)
	}
	if e = os.WriteFile(file, pem.EncodeToMemory(block), 0600); e != nil {
		t.Fatal(e)
	}
	if _, _, e = connect(addr, "testuser", pin, "", file, "incorrect"); e == nil {
		t.Fatal("accepted incorrect passphrase")
	}
	sshKey, _, e := connect(addr, "testuser", pin, "", file, "temporary sample")
	if e != nil {
		t.Fatal(e)
	}
	sshKey.Close()
	c, _, e := connect(addr, "testuser", pin, "sample-login", "", "")
	if e != nil {
		t.Fatal(e)
	}
	defer c.Close()
	if _, e = deploy(c, "testuser", "sample-admin", "skip", fixture); e != nil {
		t.Fatal(e)
	}
	if logins.Load() != 1 || commands.Load() != 6 || uploads.Load() != 2 || cleaned.Load() != 1 || installs.Load() != 1 {
		t.Fatal("missing command")
	}
	reject.Store(true)
	if _, e = deploy(c, "testuser", "sample-admin", "skip", fixture); e == nil || !strings.Contains(e.Error(), "different profile") {
		t.Fatal("server rejection lost", e)
	}
	corrupt.Store(true)
	if _, e = deploy(c, "testuser", "sample-admin", "skip", fixture); e == nil || !strings.Contains(e.Error(), "Incomplete SSH") {
		t.Fatal("accepted corrupted transfer")
	}
	if cleaned.Load() != 3 || installs.Load() != 2 {
		t.Fatal("error did not clean up or ran after failed upload")
	}
	if _, e = deploy(c, "testuser", "", "x;y", fixture); e == nil {
		t.Fatal("unvalidated zone")
	}
}
func TestSSHOutputLimit(t *testing.T) {
	var b buffer
	io.Copy(&b, bytes.NewReader(make([]byte, 300000)))
	if b.b.Len() != 32768 {
		t.Fatal("ignored output cap")
	}
}
