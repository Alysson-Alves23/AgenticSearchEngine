package dev.agentvisibility.execution.application;

import static org.mockito.Mockito.*;
import static org.mockito.ArgumentMatchers.*;
import dev.agentvisibility.evidence.application.ArtifactSanitizer;
import dev.agentvisibility.execution.domain.ReservedJob;
import dev.agentvisibility.execution.domain.TransportResult;
import dev.agentvisibility.probe.domain.ProbeSpecification.Snapshot;
import dev.agentvisibility.provider.application.ProviderAdapter;
import dev.agentvisibility.provider.application.ProviderRegistry;
import dev.agentvisibility.shared.CaptureSettings;
import dev.agentvisibility.shared.Json;
import io.micrometer.core.instrument.simple.SimpleMeterRegistry;
import java.time.Instant;
import java.util.Map;
import java.util.Optional;
import org.junit.jupiter.api.Test;

class ExecuteJobUsageTest {
  @Test void missingReservationBlocksProviderDispatchAndDoesNotCommitUsage() {
    var transactions = mock(ExecutionTransactions.class);
    var adapters = mock(ProviderRegistry.class);
    var transport = mock(ProviderTransport.class);
    var settings = mock(CaptureSettings.class);
    var json = mock(Json.class);
    var job = mock(ReservedJob.class);
    var snapshot = mock(Snapshot.class);
    var adapter = mock(ProviderAdapter.class);
    var request = mock(ProviderAdapter.PreparedRequest.class);
    when(json.read(null, Snapshot.class)).thenReturn(snapshot);
    when(adapters.resolve(null)).thenReturn(adapter);
    when(adapter.prepare(snapshot)).thenReturn(request);
    when(transactions.begin(job, request)).thenReturn(true);
    when(settings.credential(null)).thenReturn("test-credential");
    when(transactions.authorized(job)).thenReturn(false);
    when(transactions.complete(eq(job), any(), any(), any(), any(), eq(false))).thenReturn(Optional.empty());
    new ExecuteJob(transactions, adapters, transport, mock(ArtifactSanitizer.class), settings, json,
        new SimpleMeterRegistry()).execute(job);
    verifyNoInteractions(transport);
    verify(transactions).complete(eq(job), any(), isNull(), isNull(), eq("INTERNAL_ERROR"), eq(false));
  }
}
