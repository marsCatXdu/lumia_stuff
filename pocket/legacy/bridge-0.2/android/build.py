"""No Gradle plugins or external Android dependencies. JDK 17/21, Android SDK 35."""

import os
import secrets
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

root = Path(__file__).resolve().parent
os.chdir(root)
out = root / "build"
out.mkdir(exist_ok=True)
sdk = Path(os.environ.get("ANDROID_HOME", Path.home() / "Android/Sdk"))
tools = Path(os.environ.get("BUILD_TOOLS", sdk / "build-tools/35.0.0"))
jar = Path(os.environ.get("ANDROID_JAR", sdk / "platforms/android-35/android.jar"))


def run(*args):
    subprocess.run(list(map(str, args)), check=True)


def tool(name):
    return tools / (name + (".exe" if sys.platform == "win32" else ""))


run(tool("aapt2"), "compile", "--dir", "res", "-o", out / "compiled.zip")
run(
    tool("aapt2"),
    "link",
    "-I",
    jar,
    "--manifest",
    "AndroidManifest.xml",
    "-o",
    out / "raw.apk",
    out / "compiled.zip",
)
classes = out / "classes"
if classes.exists():
    shutil.rmtree(classes)
classes.mkdir()
run(
    "java",
    "-m",
    "jdk.compiler/com.sun.tools.javac.Main",
    "-source",
    "8",
    "-target",
    "8",
    "-Xlint:-options",
    "-encoding",
    "UTF-8",
    "-bootclasspath",
    os.pathsep.join([str(tools / "core-lambda-stubs.jar"), str(jar)]),
    "-d",
    classes,
    *sorted(Path("src").rglob("*.java")),
)
run(
    "java",
    "-cp",
    tools / "lib/d8.jar",
    "com.android.tools.r8.D8",
    "--lib",
    jar,
    "--min-api",
    "26",
    "--output",
    out,
    *sorted(classes.rglob("*.class")),
)
with zipfile.ZipFile(out / "raw.apk", "a") as z:
    z.write(out / "classes.dex", "classes.dex")
run(tool("zipalign"), "-f", "4", out / "raw.apk", out / "aligned.apk")
key = Path(os.environ.get("POCKET_KEYSTORE", Path.home() / ".pocketbridge/android.p12")).resolve()
passwd = key.with_suffix(".pass")
if not key.exists():
    key.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with os.fdopen(os.open(passwd, os.O_WRONLY | os.O_EXCL | os.O_CREAT, 0o600), "w") as f:
        f.write(secrets.token_urlsafe(32))
    run(
        "keytool",
        "-genkeypair",
        "-keystore",
        key,
        "-storetype",
        "PKCS12",
        "-alias",
        "bridge",
        "-storepass:file",
        passwd,
        "-keyalg",
        "RSA",
        "-keysize",
        "3072",
        "-validity",
        "10000",
        "-dname",
        "CN=Pocket Bridge local build",
    )
    key.chmod(0o600)
signer = ["java", "-jar", tools / "lib/apksigner.jar"]
apk = out / "PocketBridge.apk"
run(
    *signer,
    "sign",
    "--ks",
    key,
    "--ks-pass",
    "file:" + str(passwd),
    "--ks-key-alias",
    "bridge",
    "--out",
    apk,
    out / "aligned.apk",
)
run(*signer, "verify", "--verbose", "--print-certs", apk)
run(tool("zipalign"), "-c", "4", apk)
print(apk)
