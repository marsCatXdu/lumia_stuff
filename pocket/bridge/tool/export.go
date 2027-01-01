package main

import (
	"archive/tar"
	"compress/gzip"
	"encoding/json"
	"errors"
	"os"
	"pocketbridge/kit"
)

// The export path is explicitly chosen by the operator. The archive is
// unencrypted and must never be put in the directory shared with phones.
func deploymentInput(p kit.Profile, stored string) ([]byte, error) {
	if stored == "" {
		return []byte(p.Text()), nil
	}
	var cfg kit.Config
	if json.Unmarshal([]byte(stored), &cfg) != nil || cfg.Fingerprint() != p.Fingerprint() || cfg.Address() != p.Address() {
		return nil, errors.New("The saved setup belongs to another relay.")
	}
	if _, e := cfg.Validate(); e != nil {
		return nil, e
	}
	return json.Marshal(cfg)
}
func exportArchive(path string, payload []byte) error {
	exe, e := unpack()
	if e != nil {
		return e
	}
	f, e := os.OpenFile(path, os.O_CREATE|os.O_EXCL|os.O_WRONLY, 0600)
	if e != nil {
		return errors.New("Choose an unused file name in a private local folder.")
	}
	complete := false
	defer func() {
		if !complete {
			f.Close()
			os.Remove(path)
		}
	}()
	gz := gzip.NewWriter(f)
	ar := tar.NewWriter(gz)
	for _, item := range []struct {
		name string
		body []byte
		mode int64
	}{{"pocketbridge", exe, 0700}, {"setup.input", payload, 0600}} {
		if e = ar.WriteHeader(&tar.Header{Name: item.name, Mode: item.mode, Size: int64(len(item.body)), Typeflag: tar.TypeReg}); e != nil {
			return e
		}
		if _, e = ar.Write(item.body); e != nil {
			return e
		}
	}
	if e = ar.Close(); e != nil {
		return e
	}
	if e = gz.Close(); e != nil {
		return e
	}
	if e = f.Sync(); e != nil {
		return e
	}
	if e = f.Close(); e != nil {
		return e
	}
	complete = true
	return nil
}
