package top.uigpt.service;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;
import org.springframework.web.server.ResponseStatusException;
import top.uigpt.entity.KnowledgeBase;
import top.uigpt.entity.User;
import top.uigpt.repository.KnowledgeBaseRepository;
import top.uigpt.repository.KnowledgeDocumentRepository;
import top.uigpt.repository.UserRepository;

import java.util.Optional;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.Mockito.when;

@ExtendWith(MockitoExtension.class)
class KnowledgeBaseServiceTest {

    @Mock
    private KnowledgeBaseRepository knowledgeBaseRepository;
    @Mock
    private KnowledgeDocumentRepository knowledgeDocumentRepository;
    @Mock
    private UserRepository userRepository;
    @Mock
    private AdminAuthorizationService adminAuthorizationService;
    @Mock
    private RagService ragService;

    private KnowledgeBaseService service;

    @BeforeEach
    void setUp() {
        service =
                new KnowledgeBaseService(
                        knowledgeBaseRepository,
                        knowledgeDocumentRepository,
                        userRepository,
                        adminAuthorizationService,
                        ragService);
    }

    @Test
    void getPrivateBaseRejectsAnotherOwner() {
        User bob = new User();
        bob.setId(2L);
        bob.setUsername("bob");

        KnowledgeBase bobBase = new KnowledgeBase();
        bobBase.setId(42L);
        bobBase.setUserId(2L);
        bobBase.setName("bob-private");
        bobBase.setPublicBase(false);

        when(knowledgeBaseRepository.findById(42L)).thenReturn(Optional.of(bobBase));
        when(userRepository.findByUsername("alice")).thenReturn(Optional.of(aliceUser()));

        assertThatThrownBy(() -> service.requireOwnedBase("alice", 42L))
                .isInstanceOf(ResponseStatusException.class);
    }

    @Test
    void requireOwnedBaseAllowsOwner() {
        KnowledgeBase aliceBase = new KnowledgeBase();
        aliceBase.setId(7L);
        aliceBase.setUserId(1L);
        aliceBase.setName("alice-private");
        aliceBase.setPublicBase(false);

        when(knowledgeBaseRepository.findById(7L)).thenReturn(Optional.of(aliceBase));
        when(userRepository.findByUsername("alice")).thenReturn(Optional.of(aliceUser()));

        KnowledgeBase got = service.requireOwnedBase("alice", 7L);
        assertThat(got.getId()).isEqualTo(7L);
    }

    @Test
    void requireWritableBaseRejectsNonAdminOnPublic() {
        KnowledgeBase pub = new KnowledgeBase();
        pub.setId(1L);
        pub.setPublicBase(true);
        pub.setName("公共知识库");

        when(knowledgeBaseRepository.findById(1L)).thenReturn(Optional.of(pub));
        when(userRepository.findByUsername("alice")).thenReturn(Optional.of(aliceUser()));
        when(adminAuthorizationService.isSuperAdmin("alice")).thenReturn(false);

        assertThatThrownBy(() -> service.requireWritableBase("alice", 1L))
                .isInstanceOf(ResponseStatusException.class);
    }

    private static User aliceUser() {
        User alice = new User();
        alice.setId(1L);
        alice.setUsername("alice");
        return alice;
    }
}
