from dataclasses import dataclass


@dataclass(frozen=True)
class ScriptSource:
    name: str
    reference: str


def capture_source(name: str, reference: str = '') -> ScriptSource:
    if not isinstance(name, str) or not name.strip():
        raise ValueError('请填写讲词来源。')
    if not isinstance(reference, str):
        raise ValueError('出处须为文字。')
    return ScriptSource(name, reference)


def encode_source(source: ScriptSource) -> dict[str, str]:
    return {'name': source.name, 'reference': source.reference}


def decode_source(record: dict[str, str]) -> ScriptSource:
    return ScriptSource(record['name'], record['reference'])
