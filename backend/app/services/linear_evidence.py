"""Model context uses reviewed passages; the KG retains provider-returned full text."""


def quoted_evidence(evidence, nodes):
    passages = {}
    for node in nodes:
        for quote in node.quotes:
            passages.setdefault(quote.source_id, []).append(quote.text)
    result = []
    for source in evidence:
        quotes = [*passages.get(source.id, []), *(source.review or {}).get('accepted_quotes', [])]
        normalized = ''.join(source.content.split())
        quotes = list(dict.fromkeys(q for q in quotes if ''.join(q.split()) in normalized))
        value = source.model_dump(mode='json', exclude={'review'})
        value.update(content='\n\n'.join(quotes), content_scope='reviewed_quotes')
        result.append(value)
    return result
