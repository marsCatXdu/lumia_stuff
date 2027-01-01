package org.pocketbridge.sender;

import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;

// Reads test-only inputs on stdin. Uses the same Java class as the APK.
public class WireFixture {
  public static void main(String[] args) throws Exception {
    BufferedReader in =
        new BufferedReader(new InputStreamReader(System.in, StandardCharsets.UTF_8));
    Wire phone = new Wire(in.readLine());
    String s;
    while ((s = in.readLine()) != null) System.out.println(phone.seal(s));
  }
}
