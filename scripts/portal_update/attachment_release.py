"""Direct school-to-attachment transition only. Both sides use the existing schema 29."""

TRANSITION = 'classwork-3d1ca87cd4ba-81c570880dc0'
REVERSE = 'classwork-81c570880dc0-3d1ca87cd4ba'
COMMITS = {
    1: '3d1ca87cd4bab7af79e563882b7354489ce38dfb',
    2: '81c570880dc046dc3110f98dc56bb60676ad38b7',
}
RELEASES = {
    "1263125d09b529a385abb6589784fe870ca1b4aa38117074e4155d176ce5e019": ('standard', 1),
    "1e8bacbc9bf75a7e59dcf8c50d4d646f55226572227739852d46ad7c42782c91": ('google', 1),
    "c4c538c9f0de83538338a8d8aa3360462ce63099c0c3937d4cb66b73d999737b": ('standard', 2),
    "98c003320e7593024fa63ab53c43219db7ec287c765f1a22489a8c4fc9a54ee8": ('google', 2),
}
PAYLOADS = {
    ('standard', 1): 'd4fbc3ef9296171c7b052a5d7af59d716b1865ca039f170d9bb5b29811dc139a',
    ('google', 1): '96415d15c59d85a304ed7ef2918cffd5ab9a7521c449488a075fcd5752b192d0',
    ('standard', 2): 'd7bfeb992f5211960b8c88c32316d0fe6c6e293281a8025fa62df5b366268303',
    ('google', 2): '6c4adf7b2ec9f07cbea19e6f1cfce20ee86da40f9202d800381a84bc2ef40507',
}
EXAMPLES = {
    ('standard', 1): '5eebb25ad2cbf6335a5a9ac0a5f23eb31a1892261eb2edfbfbfe398682a5125d',
    ('google', 1): '5876951431a9ed3bedeade28a4339cc9afe2d1ced948611abfc840a1334afb17',
    ('standard', 2): '5eebb25ad2cbf6335a5a9ac0a5f23eb31a1892261eb2edfbfbfe398682a5125d',
    ('google', 2): '5876951431a9ed3bedeade28a4339cc9afe2d1ced948611abfc840a1334afb17',
}
INSTALLERS = {
    ('standard', 1): '5d11b00cb410b6abd0233bfde02c485758548e666c554ee837210f1307a3897e',
    ('google', 1): '4a38359d18dce756dd69d6cbba6763a5361d24518468cbb47a9ce93e74609e41',
    ('standard', 2): 'ed7474103015fe5553f1baff4b873ef4a903e53c8b063110a3353aaa7c2b1d66',
    ('google', 2): '8675cd6b61db8ddb2615450b74c4170377e5a2e81f97944a23e6be6265ab028f',
}
ARCHIVES = {
    "standard": '63a2a3badac8682996a01ddeef7e0bc39cde29817665107b2701b5c30d79eef0',
    "google": '1c332f6a549fcacc2ebeee3f9b5344173b29d9ad0a9833108fdb58930649f6e0',
}
