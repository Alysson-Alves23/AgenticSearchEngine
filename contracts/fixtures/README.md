Fixtures sintéticas, sem credenciais ou dados reais. Representam os envelopes de
resposta dos providers usados pela Capture Layer. Não garantem disponibilidade
de modelos; `fixture-model` é um identificador fictício.

Consumers devem usar os bytes dos artifacts e o respectivo `content_type`.
Os formatos dos providers são diferentes; não converter o JSON antes de conferir
SHA-256. O envelope público de consulta de runs está em `../openapi.yaml`.
