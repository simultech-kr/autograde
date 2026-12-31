"""Direct school-to-operations transition only. Both sides use the existing schema 29."""

TRANSITION = 'classwork-3d1ca87cd4ba-e27cbae6b282'
REVERSE = 'classwork-e27cbae6b282-3d1ca87cd4ba'
COMMITS = {
    1: '3d1ca87cd4bab7af79e563882b7354489ce38dfb',
    2: 'e27cbae6b2823a8b7250ffa010e7726a0f7cca09',
}
RELEASES = {
    "1263125d09b529a385abb6589784fe870ca1b4aa38117074e4155d176ce5e019": ('standard', 1),
    "1e8bacbc9bf75a7e59dcf8c50d4d646f55226572227739852d46ad7c42782c91": ('google', 1),
    "537e37e00545633a6bf5b028108732b7bccb785bfe6523a5fd24cd371e5efb6e": ('standard', 2),
    "9e11a090a9e7081f3361c76c4aa0e24e8cca6b12b6e842321140971778548593": ('google', 2),
}
PAYLOADS = {
    ('standard', 1): 'd4fbc3ef9296171c7b052a5d7af59d716b1865ca039f170d9bb5b29811dc139a',
    ('google', 1): '96415d15c59d85a304ed7ef2918cffd5ab9a7521c449488a075fcd5752b192d0',
    ('standard', 2): 'c5f3a5274117481924a79ea41661f8f448f9e3846eeb494aacd826e49e497816',
    ('google', 2): '3f2e83e1a210f4fd65623aa849d86f58fe6da0d069d999d1508eca7dc6be37c0',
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
    ('standard', 2): '23843d5a51d6d2d2da0275287da89a7b17ffbac95cf64fa5bc3893ce18d13623',
    ('google', 2): '2a83eec19055b461d33f509703a6a707d886f53d7d4e08740beb190e5150771f',
}
ARCHIVES = {
    "standard": '95ea2085cc59974c1ae033187ab10a1aebee90644f21a8d73b08db109c1b7bd4',
    "google": '3ea582467c94305d407d0583d46686d087c07e2094a2bcd84dbd623cedce0fb1',
}
