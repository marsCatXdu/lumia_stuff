package org.pocketbridge.sender;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.SecureRandom;
import java.util.Base64;
import java.util.Locale;
import java.util.zip.CRC32;
import javax.crypto.Cipher;
import javax.crypto.spec.GCMParameterSpec;
import javax.crypto.spec.SecretKeySpec;

/** Shared with the workstation interoperability test. No Android dependencies. */
final class Wire {
  private static final SecureRandom RANDOM = new SecureRandom();
  final String ip, token, code;
  private final byte[] key;

  Wire(String supplied) {
    code = supplied.replaceAll("\\s+", "").toLowerCase(Locale.ROOT);
    String[] p = code.split("/", -1);
    if (p.length != 5
        || !"a".equals(p[0])
        || !p[1].matches("[0-9]{1,3}(\\.[0-9]{1,3}){3}")
        || !p[2].matches("[a-f0-9]{32}")
        || !p[3].matches("[a-f0-9]{32}")) throw new IllegalArgumentException();
    for (String oct : p[1].split("\\.")) {
      int n = Integer.parseInt(oct);
      if (n > 255 || !Integer.toString(n).equals(oct)) throw new IllegalArgumentException();
    }
    CRC32 crc = new CRC32();
    crc.update(code.substring(0, code.lastIndexOf('/')).getBytes(StandardCharsets.US_ASCII));
    if (!String.format(Locale.ROOT, "%08x", crc.getValue()).equals(p[4]))
      throw new IllegalArgumentException();
    ip = p[1];
    token = p[2];
    key = new byte[16];
    for (int i = 0; i < 16; i++)
      key[i] = (byte) Integer.parseInt(p[3].substring(i * 2, i * 2 + 2), 16);
  }

  private static String hex(byte[] input) {
    final String digits = "0123456789abcdef";
    StringBuilder s = new StringBuilder();
    for (byte b : input) s.append(digits.charAt((b & 255) >>> 4)).append(digits.charAt(b & 15));
    return s.toString();
  }

  static String fingerprint(String id) throws Exception {
    return hex(MessageDigest.getInstance("SHA-256").digest(id.getBytes(StandardCharsets.UTF_8)));
  }

  String seal(String json) throws Exception {
    byte[] id = new byte[16], iv = new byte[12];
    RANDOM.nextBytes(id);
    RANDOM.nextBytes(iv);
    String uid = hex(id);
    Cipher c = Cipher.getInstance("AES/GCM/NoPadding");
    c.init(Cipher.ENCRYPT_MODE, new SecretKeySpec(key, "AES"), new GCMParameterSpec(128, iv));
    c.updateAAD(uid.getBytes(StandardCharsets.US_ASCII));
    byte[] cipher = c.doFinal(json.getBytes(StandardCharsets.UTF_8));
    byte[] box = new byte[iv.length + cipher.length];
    if (box.length > 8192) throw new IllegalArgumentException("oversize");
    System.arraycopy(iv, 0, box, 0, iv.length);
    System.arraycopy(cipher, 0, box, iv.length, cipher.length);
    return "{\"id\":\"" + uid + "\",\"box\":\"" + Base64.getEncoder().encodeToString(box) + "\"}";
  }
}
