package dev.agentvisibility;

import static org.assertj.core.api.Assertions.*;

import java.nio.file.*;
import org.junit.jupiter.api.Test;

/** Enforces inward dependencies without adding a runtime framework. */
class ArchitectureTest {
  @Test
  void domainHasNoFrameworkOrInfrastructureDependencies() throws Exception {
    try (var files = Files.walk(Path.of("src/main/java/dev/agentvisibility"))) {
      for (Path file :
          files
              .filter(p -> p.toString().endsWith(".java") && p.toString().contains("domain"))
              .toList()) {
        String source = Files.readString(file);
        assertThat(source)
            .as(file.toString())
            .doesNotContain(
                "import org.springframework",
                "import jakarta.",
                "import com.fasterxml",
                ".infrastructure.",
                ".application.",
                ".api.");
      }
    }
  }

  @Test
  void applicationsAndControllersDoNotImportConcreteAdapters() throws Exception {
    try (var files = Files.walk(Path.of("src/main/java/dev/agentvisibility"))) {
      for (Path file :
          files
              .filter(
                  p ->
                      p.toString().endsWith(".java")
                          && (p.toString().contains("application") || p.toString().contains("api")))
              .toList()) {
        assertThat(Files.readString(file))
            .as(file.toString())
            .doesNotContain(
                ".infrastructure.", "import org.springframework.jdbc", "import java.net.http");
      }
    }
  }
}
