package top.uigpt.dto;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Size;
import lombok.Getter;
import lombok.Setter;

@Getter
@Setter
public class KnowledgeBaseCreateRequest {

    @NotBlank
    @Size(max = 128)
    private String name;

    @Size(max = 1000)
    private String description;
}
