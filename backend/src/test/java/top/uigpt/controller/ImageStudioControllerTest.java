package top.uigpt.controller;

import org.junit.jupiter.api.Test;

import static org.junit.jupiter.api.Assertions.assertTrue;

class ImageStudioControllerTest {

    @Test
    void strictFidelityPromptLocksUnmentionedContent() {
        String prompt = ImageStudioController.strictFidelityPrompt("把沙发改成蓝色");

        assertTrue(prompt.contains("把沙发改成蓝色"));
        assertTrue(prompt.contains("only the explicitly requested detail"));
        assertTrue(prompt.contains("unmentioned"));
    }

    @Test
    void detectsJpegInsteadOfLabellingEveryImageAsPng() {
        assertTrue(ImageStudioController.sniffImageMime(new byte[] {(byte) 0xff, (byte) 0xd8, 0x00}).equals("image/jpeg"));
    }
}
