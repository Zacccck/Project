package com.codeweaver.corebackend.web;

import jakarta.validation.constraints.NotBlank;

public record StartRequest(@NotBlank String prompt) {
}
