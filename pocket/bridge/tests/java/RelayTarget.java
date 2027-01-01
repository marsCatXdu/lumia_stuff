package org.pocketbridge.sender;

import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.security.KeyStore;
import java.security.MessageDigest;
import java.security.cert.CertificateFactory;
import java.security.cert.X509Certificate;
import java.util.Arrays;
import java.util.Base64;
import java.util.Locale;
import javax.net.ssl.HttpsURLConnection;
import javax.net.ssl.SSLContext;
import javax.net.ssl.TrustManagerFactory;

/** Public connection file. Use a private trust store for this one HTTPS connection. */
final class RelayTarget {
  final String ip, host, fingerprint, profile;
  private final X509Certificate root;

  static RelayTarget read(InputStream stream) throws Exception {
    ByteArrayOutputStream buf = new ByteArrayOutputStream();
    byte[] bytes = new byte[512];
    for (int n; (n = stream.read(bytes)) != -1; ) {
      if (buf.size() + n > 8192) throw new IllegalArgumentException("File too large");
      buf.write(bytes, 0, n);
    }
    return new RelayTarget(new String(buf.toByteArray(), StandardCharsets.US_ASCII));
  }

  RelayTarget(String text) throws Exception {
    profile = text.trim().replace("\r\n", "\n");
    String[] lines = profile.split("\n", -1);
    if (lines.length != 4
        || !lines[0].equals("PB1")
        || !lines[1].matches("[0-9]{1,3}(\\.[0-9]{1,3}){3}")
        || !lines[2].matches("[1-9][0-9]{3,4}")) throw new IllegalArgumentException();
    ip = lines[1];
    for (String oct : ip.split("\\.")) {
      int n = Integer.parseInt(oct);
      if (n > 255 || !Integer.toString(n).equals(oct)) throw new IllegalArgumentException();
    }
    int port = Integer.parseInt(lines[2]);
    if (port < 1024 || port > 65535 || port == 8008) throw new IllegalArgumentException();
    host = ip + ":" + port;
    byte[] der = Base64.getDecoder().decode(lines[3]);
    root =
        (X509Certificate)
            CertificateFactory.getInstance("X.509")
                .generateCertificate(new ByteArrayInputStream(der));
    if (!Arrays.equals(root.getEncoded(), der) || root.getBasicConstraints() != 0)
      throw new IllegalArgumentException("Expected a private root");
    root.verify(root.getPublicKey());
    root.checkValidity();
    StringBuilder digest = new StringBuilder();
    for (byte b : MessageDigest.getInstance("SHA-256").digest(der)) {
      digest.append(String.format(Locale.ROOT, "%02X", b & 255));
    }
    fingerprint = digest.toString();
  }

  HttpsURLConnection connect(String pairedIp) throws Exception {
    if (!ip.equals(pairedIp)) throw new IllegalArgumentException("Wrong IP");
    KeyStore store = KeyStore.getInstance(KeyStore.getDefaultType());
    store.load(null, null);
    store.setCertificateEntry("pocketbridge", root);
    TrustManagerFactory trust =
        TrustManagerFactory.getInstance(TrustManagerFactory.getDefaultAlgorithm());
    trust.init(store);
    SSLContext tls = SSLContext.getInstance("TLS");
    tls.init(null, trust.getTrustManagers(), null);
    HttpsURLConnection c =
        (HttpsURLConnection) new URL("https://" + host + "/v1/events").openConnection();
    c.setSSLSocketFactory(tls.getSocketFactory());
    // Keep the platform HTTPS hostname / IP check. Never follow a redirect with credentials.
    c.setInstanceFollowRedirects(false);
    return c;
  }
}
