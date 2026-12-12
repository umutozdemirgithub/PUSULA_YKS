// RC25: reviewed JDOM2 security update for the three observed plugin buildscript scopes.
// Configure before evaluationDependsOn and before child build scripts resolve classpath.
val pusulaJdomBuildscriptProjects = setOf(
    ":flutter_plugin_android_lifecycle",
    ":image_picker_android",
    ":sqflite_android",
)
// RC27: same three verified buildscript scopes, eleven Netty modules.
val pusulaNettyModules = setOf(
    "netty-buffer",
    "netty-codec",
    "netty-codec-http",
    "netty-codec-http2",
    "netty-codec-socks",
    "netty-common",
    "netty-handler",
    "netty-handler-proxy",
    "netty-resolver",
    "netty-transport",
    "netty-transport-native-unix-common",
)
subprojects {
    if (path in pusulaJdomBuildscriptProjects) {
        buildscript.configurations.matching { it.name == "classpath" }.configureEach {
            resolutionStrategy.eachDependency {
                if (requested.group == "org.jdom" && requested.name == "jdom2") {
                    useVersion("2.0.6.1")
                    because("Pusula RC24 verified GHSA-2363-cqg2-863c security update")
                }
                if (requested.group == "io.netty" && requested.name in pusulaNettyModules) {
                    useVersion("4.1.142.Final")
                    because("Pusula RC26 verified Netty security update")
                }
            }
        }
    }
}

allprojects {
    repositories {
        google()
        mavenCentral()
    }
}

val newBuildDir: Directory =
    rootProject.layout.buildDirectory
        .dir("../../build")
        .get()
rootProject.layout.buildDirectory.value(newBuildDir)

subprojects {
    val newSubprojectBuildDir: Directory = newBuildDir.dir(project.name)
    project.layout.buildDirectory.value(newSubprojectBuildDir)
}
subprojects {
    project.evaluationDependsOn(":app")
}

tasks.register<Delete>("clean") {
    delete(rootProject.layout.buildDirectory)
}
