package top.uigpt.config;

import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import org.springframework.boot.DefaultBootstrapContext;
import org.springframework.boot.WebApplicationType;
import org.springframework.boot.autoconfigure.data.redis.RedisProperties;
import org.springframework.boot.builder.SpringApplicationBuilder;
import org.springframework.boot.context.properties.bind.Binder;
import org.springframework.boot.env.EnvironmentPostProcessorsFactory;
import org.springframework.boot.logging.DeferredLogs;
import org.springframework.context.annotation.Configuration;

import java.nio.file.Files;
import java.nio.file.Path;

import static org.assertj.core.api.Assertions.assertThat;

class MirenConfigurationTest {
    @Configuration(proxyBeanMethods = false)
    static class ConfigOnly {}

    @Test
    void bindsAddonCredentialsUsingTheSpringPropertiesConsumedByRedisson() {
        try (var context = new SpringApplicationBuilder(ConfigOnly.class).web(WebApplicationType.NONE)
                .run("--spring.profiles.active=miren", "--UIGPT_DOTENV_ENABLED=false",
                        "--MYSQL_HOST=db.test", "--MYSQL_PORT=3307", "--MYSQL_DATABASE=app_test",
                        "--MYSQL_USER=app_user", "--MYSQL_PASSWORD=mysql:secret",
                        "--REDIS_HOST=cache.test", "--REDIS_PORT=6380", "--REDIS_PASSWORD=redis:secret",
                        "--PORT=8088")) {
            var env = context.getEnvironment();
            assertThat(env.getProperty("spring.datasource.url")).startsWith("jdbc:mysql://db.test:3307/app_test?");
            assertThat(env.getProperty("spring.datasource.username")).isEqualTo("app_user");
            assertThat(env.getProperty("spring.datasource.password")).isEqualTo("mysql:secret");
            var redis = Binder.get(env).bind("spring.data.redis", RedisProperties.class).get();
            assertThat(redis.getHost()).isEqualTo("cache.test");
            assertThat(redis.getPort()).isEqualTo(6380);
            assertThat(redis.getPassword()).isEqualTo("redis:secret");
            assertThat(env.getProperty("server.port")).isEqualTo("8088");
            assertThat(env.getProperty("uigpt.rag.enabled", Boolean.class)).isFalse();
            assertThat(env.getPropertySources().contains("dotEnvFile")).isFalse();
        }
    }

    @Test
    void bootDiscoversTheDevelopmentDotenvLoaderAndItReadsExportLines(@TempDir Path dir) throws Exception {
        assertThat(EnvironmentPostProcessorsFactory.fromSpringFactories(getClass().getClassLoader())
                .getEnvironmentPostProcessors(new DeferredLogs(), new DefaultBootstrapContext()))
                .anyMatch(DotEnvEnvironmentPostProcessor.class::isInstance);
        Path file = Files.writeString(dir.resolve(".env"), "export EXPORTED='first=value'\nPLAIN=second\n");
        assertThat(DotEnvEnvironmentPostProcessor.parseDotEnv(file))
                .containsEntry("EXPORTED", "first=value").containsEntry("PLAIN", "second");
    }
}
