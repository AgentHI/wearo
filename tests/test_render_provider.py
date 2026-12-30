import base64
import io
from collections.abc import Callable

import pytest
from PIL import Image

from apps.api.wearo_api.render_provider import (
    APPAREL_ACCESSORY_NEGATIVE_PROMPT,
    APPAREL_ACCESSORY_PRESERVATION_PROMPT,
    PERSON_PRESERVATION_FINAL_CHECK,
    PERSON_PRESERVATION_NEGATIVE_PROMPT,
    PERSON_PRESERVATION_PROMPT,
    BytePlusImageGenerationAdapter,
    HttpResponse,
    MultipartFile,
    OpenAIImageDesignAdapter,
    OpenAIImageEditAdapter,
    ProviderError,
    RenderQuality,
    RenderRequest,
    VertexTryOnAdapter,
    apparel_accessory_negative_prompt,
    apparel_accessory_preserving_prompt,
    person_preserving_negative_prompt,
    person_preserving_prompt,
    render_prompt,
    runware_aspect_dimensions,
)


class Tokens:
    def token(self) -> str:
        return "access-token"


class Transport:
    def __init__(self, responses: list[HttpResponse]) -> None:
        self.responses = responses
        self.calls: list[tuple[str, dict[str, object], dict[str, str], int]] = []

    def post_json(
        self, url: str, payload: dict[str, object], headers: dict[str, str], timeout_seconds: int
    ) -> HttpResponse:
        self.calls.append((url, payload, headers, timeout_seconds))
        return self.responses.pop(0)


class MultipartTransport:
    def __init__(self, responses: list[HttpResponse]) -> None:
        self.responses = responses
        self.calls: list[tuple[str, dict[str, str], list[MultipartFile], dict[str, str], int]] = []

    def post_multipart(
        self,
        url: str,
        fields: dict[str, str],
        files: list[MultipartFile],
        headers: dict[str, str],
        timeout_seconds: int,
    ) -> HttpResponse:
        self.calls.append((url, fields, files, headers, timeout_seconds))
        return self.responses.pop(0)

    def post_multipart_stream(
        self,
        url: str,
        fields: dict[str, str],
        files: list[MultipartFile],
        headers: dict[str, str],
        timeout_seconds: int,
        on_event: Callable[[dict[str, object]], None],
    ) -> HttpResponse:
        response = self.post_multipart(url, fields, files, headers, timeout_seconds)
        if response.status == 200:
            data = response.body.get("data")
            if isinstance(data, list) and data and isinstance(data[0], dict):
                on_event(
                    {
                        "type": "image_edit.partial_image",
                        "b64_json": data[0]["b64_json"],
                        "partial_image_index": 0,
                    }
                )
                on_event(
                    {
                        "type": "image_edit.completed",
                        "b64_json": data[0]["b64_json"],
                        "usage": response.body.get("usage"),
                    }
                )
        return response


def request(capability: str = "APPAREL") -> RenderRequest:
    return RenderRequest(b"person", b"item", "image/jpeg", "image/png", capability)


def test_render_prompt_includes_tryon_inputs_and_slot_mapping() -> None:
    prompt = render_prompt(
        "base prompt",
        RenderRequest(
            b"person",
            b"saree",
            "image/jpeg",
            "image/png",
            "APPAREL",
            item_images=(b"saree", b"pallu"),
            item_mimes=("image/png", "image/png"),
            gender="female",
            tryon_type="SAREE_OUTFIT",
            item_roles=("saree", "pallu"),
        ),
    )

    assert "Requested visual presentation: female." in prompt
    assert "Requested outfit type: Saree outfit." in prompt
    assert "IMAGE 2=Saree, IMAGE 3=Pallu" in prompt
    assert "empty optional slot" in prompt


def success() -> HttpResponse:
    return HttpResponse(
        200,
        {
            "predictions": [
                {
                    "bytesBase64Encoded": base64.b64encode(b"result").decode(),
                    "mimeType": "image/png",
                }
            ]
        },
        {"x-request-id": "provider-1"},
    )


def test_vertex_request_uses_approved_model_region_timeout_and_provenance() -> None:
    transport = Transport([success()])
    adapter = VertexTryOnAdapter(transport, Tokens(), project_id="wearo-beta")
    result = adapter.render(request())
    url, payload, headers, timeout = transport.calls[0]
    assert "asia-southeast1" in url and "virtual-try-on-001:predict" in url
    assert timeout == 120 and headers["Authorization"] == "Bearer access-token"
    assert "cGVyc29u" in str(payload)
    assert result.request_id == "provider-1" and result.image == b"result"


def test_one_transient_retry_is_same_adapter_call() -> None:
    transport = Transport([HttpResponse(503, {}, {}), success()])
    result = VertexTryOnAdapter(transport, Tokens(), project_id="wearo-beta").render(request())
    assert result.attempts == 2 and len(transport.calls) == 2


def test_permanent_failure_invalid_response_and_jewellery_fail_closed() -> None:
    for response, code in (
        (HttpResponse(400, {}, {}), "VERTEX_HTTP_400"),
        (HttpResponse(200, {}, {}), "VERTEX_INVALID_RESPONSE"),
    ):
        with pytest.raises(ProviderError) as error:
            VertexTryOnAdapter(Transport([response]), Tokens(), project_id="wearo-beta").render(
                request()
            )
        assert error.value.code == code
    with pytest.raises(ProviderError, match="CAPABILITY_UNSUPPORTED"):
        VertexTryOnAdapter(Transport([]), Tokens(), project_id="wearo-beta").render(
            request("JEWELLERY")
        )


def openai_success() -> HttpResponse:
    return HttpResponse(
        200,
        {
            "data": [{"b64_json": base64.b64encode(b"openai-result").decode()}],
            "usage": {
                "total_tokens": 100,
                "input_tokens": 50,
                "output_tokens": 50,
                "input_tokens_details": {"text_tokens": 10, "image_tokens": 40},
            },
        },
        {"x-request-id": "openai-request-1"},
    )


def test_openai_request_uses_two_references_and_records_provenance() -> None:
    transport = MultipartTransport([openai_success()])
    adapter = OpenAIImageEditAdapter(transport, api_key="secret-key")
    partials: list[tuple[bytes, str, int]] = []
    original = request()
    result = adapter.render(
        RenderRequest(
            original.person_image,
            original.item_image,
            original.person_mime,
            original.item_mime,
            original.capability,
            on_partial=lambda image, mime, index: partials.append((image, mime, index)),
        )
    )

    url, fields, files, headers, timeout = transport.calls[0]
    assert url == "https://api.openai.com/v1/images/edits"
    assert fields["model"] == "gpt-image-2.5-sunburst"
    assert fields["quality"] == "high" and fields["size"] == "1664x2496"
    assert "stream" not in fields and "partial_images" not in fields
    assert fields["prompt"] == render_prompt(OpenAIImageEditAdapter.prompt, original)
    assert "CATEGORY IS FIXED AS CLOTHING" in fields["prompt"]
    assert "Extract exactly one garment" in fields["prompt"]
    assert "discard every other visual element" in fields["prompt"]
    assert "Do not edit the face or recreate the body" in fields["prompt"]
    assert "dress, saree, blouse" in fields["prompt"]
    assert "authoritative product appearance" in fields["prompt"]
    assert "Do not recolour" in fields["prompt"]
    assert "weave, knit, grain, texture" in fields["prompt"]
    assert "PRIORITY ORDER: exact person identity first" in fields["prompt"]
    assert "original composition and aspect ratio" in fields["prompt"]
    assert "modify only pixels necessary for the wearable" in fields["prompt"]
    assert fields["prompt"].startswith(PERSON_PRESERVATION_PROMPT)
    assert "Never make the person wider, narrower" in fields["prompt"]
    assert "the person must never be changed to fit the wearable" in fields["prompt"]
    assert APPAREL_ACCESSORY_PRESERVATION_PROMPT in fields["prompt"]
    assert "Keep the head, face, ears, neck" in fields["prompt"]
    assert "jewellery" not in fields["prompt"].casefold()
    assert "earring" not in fields["prompt"].casefold()
    assert "necklace" not in fields["prompt"].casefold()
    assert [file.field_name for file in files] == ["image[]", "image[]"]
    assert [file.filename for file in files] == ["person.jpg", "item.png"]
    assert headers == {"Authorization": "Bearer secret-key"} and timeout == (15, 180)
    assert result.image == b"openai-result"
    assert result.provider == "OPENAI" and result.region == "global"
    assert result.request_id == "openai-request-1" and result.attempts == 1
    assert result.usage == {
        "total_tokens": 100,
        "input_tokens": 50,
        "output_tokens": 50,
        "input_tokens_details": {"text_tokens": 10, "image_tokens": 40},
    }
    assert partials == []


def test_openai_request_preserves_three_ordered_clothing_references() -> None:
    transport = MultipartTransport([openai_success()])
    adapter = OpenAIImageEditAdapter(transport, api_key="secret-key")
    original = request()
    adapter.render(
        RenderRequest(
            original.person_image,
            original.item_image,
            original.person_mime,
            original.item_mime,
            original.capability,
            item_images=(b"shirt", b"pants", b"blouse"),
            item_mimes=("image/png", "image/jpeg", "image/webp"),
        )
    )

    files = transport.calls[0][2]
    assert [file.filename for file in files] == [
        "person.jpg",
        "item-1.png",
        "item-2.jpg",
        "item-3.webp",
    ]
    assert [file.content for file in files[1:]] == [b"shirt", b"pants", b"blouse"]


def test_openai_design_request_preserves_three_ordered_reference_inputs() -> None:
    transport = MultipartTransport([openai_success()])
    result = OpenAIImageDesignAdapter(
        transport, api_key="secret-key", model="gpt-image-2"
    ).generate(
        prompt="Create a saree design from the ordered references.",
        references=[
            ("main-saree", b"main", "image/jpeg"),
            ("pallu", b"pallu", "image/png"),
            ("blouse", b"blouse", "image/webp"),
        ],
        safety_identifier="a" * 64,
    )

    url, fields, files, headers, timeout = transport.calls[0]
    assert url == "https://api.openai.com/v1/images/edits"
    assert fields["model"] == "gpt-image-2"
    assert fields["size"] == "1024x1024"
    assert fields["safety_identifier"] == "a" * 64
    assert [file.filename for file in files] == ["main-saree.jpg", "pallu.png", "blouse.webp"]
    assert headers == {"Authorization": "Bearer secret-key"}
    assert timeout == (15, 180)
    assert result.image == b"openai-result"


def test_openai_design_accepts_current_image_model() -> None:
    transport = MultipartTransport([openai_success()])
    adapter = OpenAIImageDesignAdapter(
        transport, api_key="secret-key", model="gpt-image-2.6-sunburst"
    )

    adapter.generate(
        prompt="Create a detailed saree design.",
        references=[("saree", b"saree", "image/jpeg")],
        safety_identifier="stable-user-hash",
    )

    assert transport.calls[0][1]["model"] == "gpt-image-2.6-sunburst"


def test_openai_design_can_generate_from_text_without_a_reference_photo() -> None:
    generation_transport = Transport([openai_success()])
    adapter = OpenAIImageDesignAdapter(
        MultipartTransport([]),
        api_key="secret-key",
        generation_transport=generation_transport,
    )

    result = adapter.generate(
        prompt="Create a maroon bridal lehenga with antique gold zardozi embroidery.",
        references=[],
        safety_identifier="stable-user-hash",
    )

    url, payload, headers, timeout = generation_transport.calls[0]
    assert url == "https://api.openai.com/v1/images/generations"
    assert payload["model"] == "gpt-image-2.6-sunburst" and payload["quality"] == "high"
    assert payload["size"] == "1024x1024"
    assert payload["safety_identifier"] == "stable-user-hash"
    assert headers["Authorization"] == "Bearer secret-key" and timeout == 180
    assert result.image == b"openai-result"


def test_person_preservation_wrappers_are_idempotent_and_keep_existing_instructions() -> None:
    existing = "Existing jewellery instructions must remain unchanged."

    prompt = person_preserving_prompt(existing)
    assert prompt.startswith(PERSON_PRESERVATION_PROMPT)
    assert existing in prompt
    assert prompt.endswith(PERSON_PRESERVATION_FINAL_CHECK)
    assert "protected no-edit region" in prompt
    assert "eye openness" in prompt
    assert "Do not regenerate, redraw, reinterpret" in prompt
    assert person_preserving_prompt(prompt) == prompt

    negative = person_preserving_negative_prompt("existing jewellery exclusions")
    assert negative.startswith(PERSON_PRESERVATION_NEGATIVE_PROMPT)
    assert negative.endswith("existing jewellery exclusions")
    assert "altered expression" in negative
    assert "changed hairline" in negative
    assert "changed eyewear" in negative
    assert person_preserving_negative_prompt(negative) == negative

    apparel = apparel_accessory_preserving_prompt(existing)
    assert apparel.startswith(existing)
    assert apparel.endswith(APPAREL_ACCESSORY_PRESERVATION_PROMPT)
    assert apparel_accessory_preserving_prompt(apparel) == apparel

    apparel_negative = apparel_accessory_negative_prompt("existing exclusions")
    assert apparel_negative.startswith(APPAREL_ACCESSORY_NEGATIVE_PROMPT)
    assert apparel_negative.endswith("existing exclusions")
    assert apparel_accessory_negative_prompt(apparel_negative) == apparel_negative


def test_runware_dimensions_preserve_person_aspect_ratio_and_pixel_budget() -> None:
    image = Image.new("RGB", (1152, 2048), "white")
    encoded = io.BytesIO()
    image.save(encoded, format="JPEG")

    assert runware_aspect_dimensions(encoded.getvalue(), target_dimension=1536) == {
        "width": 1152,
        "height": 2048,
    }
    assert runware_aspect_dimensions(encoded.getvalue(), target_dimension=1024) == {
        "width": 768,
        "height": 1344,
    }


def test_openai_streaming_mode_remains_compatible() -> None:
    transport = MultipartTransport([openai_success()])
    partials: list[tuple[bytes, str, int]] = []
    original = request()
    result = OpenAIImageEditAdapter(transport, api_key="secret-key", streaming=True).render(
        RenderRequest(
            original.person_image,
            original.item_image,
            original.person_mime,
            original.item_mime,
            original.capability,
            on_partial=lambda image, mime, index: partials.append((image, mime, index)),
        )
    )
    assert transport.calls[0][1]["stream"] == "true"
    assert transport.calls[0][1]["partial_images"] == "1"
    assert result.image == b"openai-result"
    assert partials == [(b"openai-result", "image/png", 0)]


def test_openai_adapter_applies_requested_wearo_quality() -> None:
    transport = MultipartTransport([openai_success()])
    original = request()
    OpenAIImageEditAdapter(transport, api_key="secret-key").render(
        RenderRequest(
            original.person_image,
            original.item_image,
            original.person_mime,
            original.item_mime,
            original.capability,
            quality=RenderQuality.LOW,
        )
    )
    assert transport.calls[0][1]["quality"] == "low"


def test_openai_retries_transient_status_and_fails_closed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("apps.api.wearo_api.render_provider.time.sleep", lambda _: None)
    transport = MultipartTransport([HttpResponse(429, {}, {}), openai_success()])
    result = OpenAIImageEditAdapter(
        transport,
        api_key="secret-key",
        model="gpt-image-2",
    ).render(request())
    assert result.attempts == 2 and len(transport.calls) == 2

    exhausted = MultipartTransport([HttpResponse(503, {}, {}) for _ in range(3)])
    with pytest.raises(ProviderError, match="OPENAI_HTTP_503"):
        OpenAIImageEditAdapter(exhausted, api_key="secret-key").render(request())
    assert len(exhausted.calls) == 3
    assert [files[0].content for _, _, files, _, _ in exhausted.calls] == [
        b"person",
        b"person",
        b"person",
    ]

    for response, code in (
        (HttpResponse(401, {}, {}), "OPENAI_HTTP_401"),
        (HttpResponse(200, {}, {}), "OPENAI_INVALID_RESPONSE"),
    ):
        with pytest.raises(ProviderError) as error:
            OpenAIImageEditAdapter(MultipartTransport([response]), api_key="secret-key").render(
                request()
            )
        assert error.value.code == code

    with pytest.raises(ProviderError, match="CAPABILITY_UNSUPPORTED"):
        OpenAIImageEditAdapter(MultipartTransport([]), api_key="secret-key").render(
            request("JEWELLERY")
        )


def test_openai_rejects_unknown_models_and_invalid_images() -> None:
    with pytest.raises(ValueError, match="approved OpenAI image model"):
        OpenAIImageEditAdapter(
            MultipartTransport([]), api_key="secret-key", model="chatgpt-image-latest"
        )
    with pytest.raises(ProviderError, match="PROVIDER_IMAGE_INVALID"):
        OpenAIImageEditAdapter(MultipartTransport([]), api_key="secret-key").render(
            RenderRequest(b"person", b"item", "image/gif", "image/png", "APPAREL")
        )


def byteplus_success() -> HttpResponse:
    return HttpResponse(
        200,
        {
            "data": [{"b64_json": base64.b64encode(b"byteplus-result").decode()}],
            "usage": {"generated_images": 1},
        },
        {"x-tt-logid": "byteplus-request-1"},
    )


def test_byteplus_request_uses_selected_model_and_two_reference_images() -> None:
    transport = Transport([byteplus_success()])
    adapter = BytePlusImageGenerationAdapter(
        transport, api_key="byteplus-secret", model="seedream-5-0-260128"
    )
    result = adapter.render(request())

    url, payload, headers, timeout = transport.calls[0]
    assert url == "https://ark.ap-southeast.bytepluses.com/api/v3/images/generations"
    assert payload["model"] == "seedream-5-0-260128"
    assert payload["image"] == [
        "data:image/jpeg;base64,cGVyc29u",
        "data:image/png;base64,aXRlbQ==",
    ]
    assert payload["response_format"] == "b64_json"
    assert payload["sequential_image_generation"] == "disabled"
    assert "output_format" not in payload
    assert headers["Authorization"] == "Bearer byteplus-secret" and timeout == 180
    assert result.image == b"byteplus-result"
    assert result.provider == "BYTEPLUS" and result.region == "ap-southeast-1"
    assert result.request_id == "byteplus-request-1"


def test_byteplus_flash_model_omits_unsupported_sequential_parameter() -> None:
    transport = Transport([byteplus_success()])
    adapter = BytePlusImageGenerationAdapter(
        transport, api_key="byteplus-secret", model="dola-seedream-5-0-flash-260915"
    )
    adapter.render(request())
    assert "sequential_image_generation" not in transport.calls[0][1]
    assert transport.calls[0][1]["size"] == "1664x2496"
    assert "2:3 aspect ratio" in transport.calls[0][1]["prompt"]


def test_byteplus_retries_and_fails_closed() -> None:
    transport = Transport([HttpResponse(429, {}, {}), byteplus_success()])
    result = BytePlusImageGenerationAdapter(
        transport, api_key="secret", model="seedream-model"
    ).render(request())
    assert result.attempts == 2 and len(transport.calls) == 2

    for response, code in (
        (HttpResponse(401, {}, {}), "BYTEPLUS_HTTP_401"),
        (HttpResponse(200, {}, {}), "BYTEPLUS_INVALID_RESPONSE"),
    ):
        with pytest.raises(ProviderError, match=code):
            BytePlusImageGenerationAdapter(
                Transport([response]), api_key="secret", model="seedream-model"
            ).render(request())
