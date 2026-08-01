from app.modules.merchandising.content_provider import OpenAICompatibleContentProvider


class FakeTransport:
    def post_json(self, **kwargs):
        assert kwargs["url"] == "https://provider.example.test/v1/chat/completions"
        assert kwargs["payload"]["response_format"] == {"type": "json_object"}
        return {
            "choices": [{
                "message": {
                    "content": '{"title":"Органайзер для путешествий","bullet_points":["Прочный материал"],"description":"Удобное хранение вещей.","specifications":{"Материал":"Оксфорд"},"category_query":"Органайзеры для хранения"}'
                }
            }]
        }


def test_provider_generates_structured_russian_copy_from_source_facts() -> None:
    provider = OpenAICompatibleContentProvider(
        base_url="https://provider.example.test/v1",
        api_key="test-key",
        model="test-model",
        timeout_seconds=30,
        transport=FakeTransport(),  # type: ignore[arg-type]
    )
    content = provider.generate(
        {
            "title": "旅行收纳袋",
            "specifications": {"材质": "牛津布"},
            "images": ["https://1688.example.test/main.jpg"],
        }
    )
    assert content.title == "Органайзер для путешествий"
    assert content.bullet_points == ("Прочный материал",)
    assert content.specifications == {"Материал": "Оксфорд"}
    assert content.category_query == "Органайзеры для хранения"
