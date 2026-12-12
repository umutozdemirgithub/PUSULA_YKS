# RC28 isolated Bouncy Castle candidate

RC27 accepted reference: 8b92c190ea10a6cea0a96b86e41b55855416607a, native artifact 16618943861. 256 observed Maven coordinates, 12 advisory matches, six Bouncy Castle matches. The three observed org.bouncycastle modules (bcprov, bcpkix, bcutil jdk18on) are on 1.79 and occur only in the three plugin buildscript classpaths.

Test stable 1.87, released 2026-11-11 (https://www.bouncycastle.org/resources/new-release-bouncy-castle-java-1-87/). Scope the rule to those modules and classpaths in an isolated Gradle home. Require real baseline and candidate APK builds, exact graph delta, all three JAR digests, preserved JDOM and Netty hashes, raw OSV replay and exactly six removed Bouncy Castle matches with no new matches. Unexpected graph/advisory drift is an open finding, not a waiver. This does not promote the candidate; release and included-build graphs remain unaudited.
