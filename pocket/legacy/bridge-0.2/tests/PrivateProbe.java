package org.pocketbridge.sender;

import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.net.Socket;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Paths;
import javax.net.ssl.HttpsURLConnection;
import javax.net.ssl.SSLException;
import javax.net.ssl.SSLParameters;
import javax.net.ssl.SSLSocket;

/** Exercise the APK's actual trust store and URL. Route only to the local test socket. */
public class PrivateProbe {
  static void probe(RelayTarget t, int port, String verifyIp) throws Exception {
    HttpsURLConnection c = t.connect(t.ip);
    if (c.getInstanceFollowRedirects()
        || !c.getURL().toString().equals("https://" + t.host + "/v1/events"))
      throw new AssertionError("Unexpected HTTPS configuration");
    try (Socket local = new Socket("127.0.0.1", port);
        SSLSocket ssl =
            (SSLSocket) c.getSSLSocketFactory().createSocket(local, verifyIp, port, true)) {
      ssl.setSoTimeout(4000);
      SSLParameters params = ssl.getSSLParameters();
      params.setEndpointIdentificationAlgorithm("HTTPS");
      ssl.setSSLParameters(params);
      ssl.setEnabledProtocols(new String[] {"TLSv1.2"});
      ssl.startHandshake();
      ssl.getOutputStream()
          .write(
              ("GET /health HTTP/1.1\r\nHost: " + t.host + "\r\nConnection: close\r\n\r\n")
                  .getBytes(StandardCharsets.US_ASCII));
      String status = new BufferedReader(new InputStreamReader(ssl.getInputStream())).readLine();
      if (status == null || !status.contains(" 200 ")) throw new AssertionError(status);
    }
  }

  static RelayTarget profile(String file) throws Exception {
    try (java.io.InputStream in = Files.newInputStream(Paths.get(file))) {
      return RelayTarget.read(in);
    }
  }

  public static void main(String[] args) throws Exception {
    RelayTarget t = profile(args[0]);
    int port = Integer.parseInt(args[1]);
    if (!t.fingerprint.equals(args[3]) || !t.host.equals(args[4])) throw new AssertionError();
    probe(t, port, t.ip);
    try {
      probe(t, port, "192.0.2.77");
      throw new AssertionError("Wrong IP accepted");
    } catch (SSLException expected) {
    }
    try {
      probe(profile(args[2]), port, t.ip);
      throw new AssertionError("Wrong CA accepted");
    } catch (SSLException expected) {
    }
    try {
      t.connect("192.0.2.88");
      throw new AssertionError("Wrong pairing accepted");
    } catch (IllegalArgumentException expected) {
    }
    System.out.println("PASS: Java TLS 1.2, private root, IP SAN, wrong IP/root/pair rejected.");
  }
}
