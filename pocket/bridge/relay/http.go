package main

import (
	"crypto/rand"
	"crypto/subtle"
	"database/sql"
	"encoding/base64"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	_ "github.com/mattn/go-sqlite3"
	"io"
	"net"
	"net/http"
	"net/url"
	"os"
	"pocketbridge/kit"
	"regexp"
	"strconv"
	"strings"
	"sync"
	"time"
)

const schema = "CREATE TABLE IF NOT EXISTS stream(id INTEGER PRIMARY KEY CHECK(id=1),name TEXT NOT NULL,high INTEGER NOT NULL,floor INTEGER NOT NULL); CREATE TABLE IF NOT EXISTS events(seq INTEGER PRIMARY KEY,id TEXT UNIQUE NOT NULL,box TEXT NOT NULL,received INTEGER NOT NULL);CREATE INDEX IF NOT EXISTS received_idx ON events(received);"

type relay struct {
	db         *sql.DB
	send, read string
	mu         sync.Mutex
	clients    map[string]bucket
}
type bucket struct {
	at     time.Time
	tokens float64
}
type event struct {
	Seq int64  "json:\"seq\""
	ID  string "json:\"id\""
	Box string "json:\"box\""
}
type response struct {
	Stream string  "json:\"stream\""
	Floor  int64   "json:\"floor\""
	Items  []event "json:\"items\""
	More   bool    "json:\"more\""
}

func database(path string, c kit.Config) (*relay, error) {
	st, statErr := os.Lstat(path)
	if statErr != nil && !os.IsNotExist(statErr) {
		return nil, statErr
	}
	if statErr == nil && (!st.Mode().IsRegular() || st.Size() == 0) {
		return nil, errors.New("Existing inbox is empty or is not a regular file. Restore the database before starting.")
	}
	u := url.URL{Scheme: "file", Path: path, RawQuery: "_busy_timeout=5000&_journal_mode=WAL&_txlock=immediate&_synchronous=FULL"}
	db, e := sql.Open("sqlite3", u.String())
	if e != nil {
		return nil, e
	}
	db.SetMaxOpenConns(1)
	if statErr == nil {
		var valid int
		e = db.QueryRow("SELECT count(*) FROM stream WHERE id=1 AND length(name)=24 AND high>=floor AND floor>=0 AND high-floor=(SELECT count(*) FROM events) AND high=coalesce((SELECT max(seq) FROM events),floor) AND floor+1=coalesce((SELECT min(seq) FROM events),floor+1)").Scan(&valid)
		if e != nil || valid != 1 {
			db.Close()
			return nil, errors.New("Existing inbox is incomplete or unreadable. Refusing to reset it.")
		}
	}
	r := &relay{db: db, send: c.SendSHA, read: c.ReadSHA, clients: map[string]bucket{}}
	id := make([]byte, 12)
	rand.Read(id)
	if _, e = db.Exec(schema); e == nil {
		_, e = db.Exec("INSERT OR IGNORE INTO stream VALUES(1,?,0,0)", hex.EncodeToString(id))
	}
	if e == nil {
		e = r.sweep()
	}
	if e != nil {
		db.Close()
		return nil, e
	}
	return r, nil
}
func expire(tx *sql.Tx, now int64) error {
	if _, e := tx.Exec("UPDATE stream SET floor=max(floor,high-5000,coalesce((SELECT max(seq) FROM events WHERE received<?),0))", now-7*86400); e != nil {
		return e
	}
	_, e := tx.Exec("DELETE FROM events WHERE seq <= (SELECT floor FROM stream)")
	return e
}
func (r *relay) sweep() error {
	tx, e := r.db.Begin()
	if e != nil {
		return e
	}
	defer tx.Rollback()
	if e = expire(tx, time.Now().Unix()); e != nil {
		return e
	}
	return tx.Commit()
}
func (r *relay) allow(host string) bool {
	r.mu.Lock()
	defer r.mu.Unlock()
	now := time.Now()
	b, seen := r.clients[host]
	if !seen {
		if len(r.clients) >= 8192 {
			for k, v := range r.clients {
				if now.Sub(v.at) > 15*time.Second {
					delete(r.clients, k)
				}
			}
			if len(r.clients) >= 8192 {
				return false
			}
		}
		b.tokens = 48
	} else {
		b.tokens = min(48, b.tokens+now.Sub(b.at).Seconds()*6)
	}
	b.at = now
	ok := b.tokens >= 1
	if ok {
		b.tokens--
	}
	r.clients[host] = b
	return ok
}

var ident = regexp.MustCompile("^[a-f0-9]{32}$")
var cursor = regexp.MustCompile("^after=(0|[1-9][0-9]{0,14})$")

func reject(n int, code string) (int, any, error) { return n, map[string]string{"error": code}, nil }
func fail(e error) (int, any, error)              { return 503, nil, e }
func (r *relay) route(q *http.Request) (int, any, error) {
	host, _, _ := net.SplitHostPort(q.RemoteAddr)
	if !r.allow(host) {
		return reject(429, "rate")
	}
	path := q.URL.EscapedPath()
	if path == "/health" && q.Method == "GET" {
		var high int64
		if e := r.db.QueryRow("SELECT high FROM stream WHERE id=1").Scan(&high); e != nil {
			return fail(e)
		}
		return 200, map[string]bool{"ok": true}, nil
	}
	if path != "/v1/events" {
		return reject(404, "path")
	}
	write := q.Method == "POST"
	if !write && q.Method != "GET" {
		return reject(405, "method")
	}
	want := r.read
	if write {
		want = r.send
	}
	token, ok := strings.CutPrefix(q.Header.Get("Authorization"), "Bearer ")
	if !ok || len(q.Header.Values("Authorization")) != 1 || !ident.MatchString(token) || subtle.ConstantTimeCompare([]byte(kit.Hash([]byte(token))), []byte(want)) != 1 {
		return reject(401, "auth")
	}
	if !write {
		return r.pull(q.URL.RawQuery)
	}
	if q.URL.RawQuery != "" {
		return reject(400, "query")
	}
	if !strings.EqualFold(strings.Split(q.Header.Get("Content-Type"), ";")[0], "application/json") {
		return reject(415, "media")
	}
	if q.ContentLength > 12288 || q.ContentLength < 1 {
		return reject(413, "size")
	}
	body, e := io.ReadAll(io.LimitReader(q.Body, 12289))
	var fields map[string]string
	if e != nil || int64(len(body)) != q.ContentLength || json.Unmarshal(body, &fields) != nil || len(fields) != 2 || !ident.MatchString(fields["id"]) {
		return reject(400, "bad_envelope")
	}
	box := fields["box"]
	raw, e := base64.StdEncoding.Strict().DecodeString(box)
	if e != nil || len(raw) < 30 || len(raw) > 8192 || base64.StdEncoding.EncodeToString(raw) != box {
		return reject(400, "bad_envelope")
	}
	return r.push(fields["id"], box)
}
func (r *relay) push(id, box string) (int, any, error) {
	tx, e := r.db.Begin()
	if e != nil {
		return fail(e)
	}
	defer tx.Rollback()
	now := time.Now().Unix()
	if e = expire(tx, now); e != nil {
		return fail(e)
	}
	var seq int64
	var old string
	e = tx.QueryRow("SELECT seq,box FROM events WHERE id=?", id).Scan(&seq, &old)
	code := 200
	if errors.Is(e, sql.ErrNoRows) {
		code = 201
		if _, e = tx.Exec("UPDATE stream SET high=high+1 WHERE id=1"); e != nil {
			return fail(e)
		}
		if e = tx.QueryRow("SELECT high FROM stream").Scan(&seq); e != nil {
			return fail(e)
		}
		if _, e = tx.Exec("INSERT INTO events VALUES(?,?,?,?)", seq, id, box, now); e != nil {
			return fail(e)
		}
		if e = expire(tx, now); e != nil {
			return fail(e)
		}
	} else if e != nil {
		return fail(e)
	} else if old != box {
		return reject(409, "id_conflict")
	}
	if e = tx.Commit(); e != nil {
		return fail(e)
	}
	return code, map[string]int64{"seq": seq}, nil
}
func (r *relay) pull(query string) (int, any, error) {
	if !cursor.MatchString(query) {
		return reject(400, "cursor")
	}
	after, _ := strconv.ParseInt(query[6:], 10, 64)
	tx, e := r.db.Begin()
	if e != nil {
		return fail(e)
	}
	defer tx.Rollback()
	if e = expire(tx, time.Now().Unix()); e != nil {
		return fail(e)
	}
	var high int64
	out := response{Items: []event{}}
	if e = tx.QueryRow("SELECT name,high,floor FROM stream").Scan(&out.Stream, &high, &out.Floor); e != nil {
		return fail(e)
	}
	if after > high {
		return reject(409, "server_behind")
	}
	rows, e := tx.Query("SELECT seq,id,box FROM events WHERE seq>? ORDER BY seq LIMIT 33", after)
	if e != nil {
		return fail(e)
	}
	defer rows.Close()
	for rows.Next() {
		var ev event
		if e = rows.Scan(&ev.Seq, &ev.ID, &ev.Box); e != nil {
			return fail(e)
		}
		out.Items = append(out.Items, ev)
	}
	if e = rows.Err(); e != nil {
		return fail(e)
	}
	if len(out.Items) > 32 {
		out.Items = out.Items[:32]
		out.More = true
	}
	if e = tx.Commit(); e != nil {
		return fail(e)
	}
	return 200, out, nil
}
func (r *relay) ServeHTTP(w http.ResponseWriter, q *http.Request) {
	code, obj, e := r.route(q)
	if e != nil {
		code, obj, _ = reject(503, "storage")
	}
	body, e := json.Marshal(obj)
	if e != nil {
		http.Error(w, "storage", 503)
		return
	}
	w.Header().Set("Cache-Control", "no-store")
	w.Header().Set("X-Content-Type-Options", "nosniff")
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	w.Header().Set("Content-Length", fmt.Sprint(len(body)))
	w.WriteHeader(code)
	w.Write(body)
}
