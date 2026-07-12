package top.uigpt.service;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;
import org.springframework.web.client.RestClient;
import top.uigpt.config.AppProperties;
import top.uigpt.entity.KnowledgeBase;
import top.uigpt.entity.User;
import top.uigpt.repository.KnowledgeBaseRepository;
import top.uigpt.repository.UserRepository;

import java.util.List;
import java.util.Optional;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.Mockito.when;

@ExtendWith(MockitoExtension.class)
class RagServiceKnowledgeScopeTest {

    @Mock
    private KnowledgeBaseRepository knowledgeBaseRepository;
    @Mock
    private UserRepository userRepository;
    @Mock
    private RestClient ragRestClient;

    private AppProperties appProperties;
    private RagService ragService;

    @BeforeEach
    void setUp() {
        appProperties = new AppProperties();
        appProperties.getRag().setEnabled(true);
        appProperties.getRag().setCollection("uigpt_kb_public");
        appProperties.getRag().setQdrantUrl("http://localhost:6333");
        appProperties.getRag().setEmbeddingBaseUrl("http://localhost:9999/v1");
        appProperties.getRag().setEmbeddingApiKey("test-key");

        ragService =
                new RagService(
                        appProperties,
                        new com.fasterxml.jackson.databind.ObjectMapper(),
                        ragRestClient,
                        knowledgeBaseRepository,
                        userRepository);
    }

    @Test
    void privateSearchUsesOnlyOwnedBaseCollections() {
        User alice = new User();
        alice.setId(9L);
        alice.setUsername("alice");
        when(userRepository.findByUsername("alice")).thenReturn(Optional.of(alice));

        KnowledgeBase privateBase = new KnowledgeBase();
        privateBase.setId(12L);
        privateBase.setUserId(9L);
        privateBase.setPublicBase(false);
        privateBase.setName("mine");
        when(knowledgeBaseRepository.findAllByUserIdAndPublicBaseFalseOrderByUpdatedAtDesc(9L))
                .thenReturn(List.of(privateBase));

        List<String> collections = ragService.collectionsForImage("alice", true);

        assertThat(collections).containsExactly("uigpt_kb_private_12", "uigpt_kb_public");
    }

    @Test
    void privateSearchOmitsPublicWhenDisabled() {
        User alice = new User();
        alice.setId(9L);
        alice.setUsername("alice");
        when(userRepository.findByUsername("alice")).thenReturn(Optional.of(alice));

        KnowledgeBase privateBase = new KnowledgeBase();
        privateBase.setId(12L);
        privateBase.setUserId(9L);
        privateBase.setPublicBase(false);
        when(knowledgeBaseRepository.findAllByUserIdAndPublicBaseFalseOrderByUpdatedAtDesc(9L))
                .thenReturn(List.of(privateBase));

        List<String> collections = ragService.collectionsForImage("alice", false);

        assertThat(collections).containsExactly("uigpt_kb_private_12");
    }

    @Test
    void clientCollectionOverrideIsIgnoredForScopedImageRetrieval() {
        User alice = new User();
        alice.setId(9L);
        alice.setUsername("alice");
        when(userRepository.findByUsername("alice")).thenReturn(Optional.of(alice));
        when(knowledgeBaseRepository.findAllByUserIdAndPublicBaseFalseOrderByUpdatedAtDesc(9L))
                .thenReturn(List.of());

        List<String> collections =
                ragService.collectionsForImageIgnoringClientOverride("alice", true, "evil_other_user_kb");

        assertThat(collections).containsExactly("uigpt_kb_public");
        assertThat(collections).doesNotContain("evil_other_user_kb");
    }
}
