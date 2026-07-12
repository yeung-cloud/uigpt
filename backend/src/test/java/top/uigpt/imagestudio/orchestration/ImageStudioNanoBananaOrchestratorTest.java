package top.uigpt.imagestudio.orchestration;

import org.junit.jupiter.api.Test;
import top.uigpt.config.AppProperties;

import java.util.List;
import java.util.concurrent.atomic.AtomicInteger;

import static org.junit.jupiter.api.Assertions.assertArrayEquals;
import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNull;

class ImageStudioNanoBananaOrchestratorTest {

    @Test
    void initialTextGenerationAlwaysReturnsFourSlotsAndKeepsFailures() {
        AtomicInteger calls = new AtomicInteger();
        ImageToolExecutor executor =
                new ImageToolExecutor() {
                    @Override
                    public byte[] nanoBananaTextToImage(
                            String prompt, String aspectRatio, String imageSize) {
                        int call = calls.getAndIncrement();
                        if (call == 1) {
                            throw new IllegalStateException("upstream failed");
                        }
                        return new byte[] {(byte) call};
                    }

                    @Override
                    public byte[] nanoBananaEditImages(
                            String prompt,
                            java.util.List<top.uigpt.service.ApiYiImageService.NanoBananaInlineImage> images,
                            String aspectRatio,
                            String imageSize) {
                        throw new UnsupportedOperationException();
                    }
                };
        ImageStudioNanoBananaOrchestrator orchestrator =
                new ImageStudioNanoBananaOrchestrator(
                        null, null, executor, new AppProperties(), null, Runnable::run);

        List<byte[]> result = orchestrator.generateFourTextCandidates("prompt", "1:1", "2K");

        assertEquals(4, result.size());
        assertArrayEquals(new byte[] {0}, result.get(0));
        assertNull(result.get(1));
        assertArrayEquals(new byte[] {2}, result.get(2));
        assertArrayEquals(new byte[] {3}, result.get(3));
    }

    @Test
    void initialEditGenerationAlwaysReturnsFourSlotsAndKeepsFailures() {
        AtomicInteger calls = new AtomicInteger();
        ImageToolExecutor executor =
                new ImageToolExecutor() {
                    @Override
                    public byte[] nanoBananaTextToImage(
                            String prompt, String aspectRatio, String imageSize) {
                        throw new UnsupportedOperationException();
                    }

                    @Override
                    public byte[] nanoBananaEditImages(
                            String prompt,
                            java.util.List<top.uigpt.service.ApiYiImageService.NanoBananaInlineImage> images,
                            String aspectRatio,
                            String imageSize) {
                        int call = calls.getAndIncrement();
                        if (call == 2) {
                            throw new IllegalStateException("upstream failed");
                        }
                        return new byte[] {(byte) call};
                    }
                };
        ImageStudioNanoBananaOrchestrator orchestrator =
                new ImageStudioNanoBananaOrchestrator(
                        null, null, executor, new AppProperties(), null, Runnable::run);

        List<byte[]> result = orchestrator.generateFourEditCandidates("prompt", List.of(), "1:1", "2K");

        assertEquals(4, result.size());
        assertArrayEquals(new byte[] {0}, result.get(0));
        assertArrayEquals(new byte[] {1}, result.get(1));
        assertNull(result.get(2));
        assertArrayEquals(new byte[] {3}, result.get(3));
    }
}
