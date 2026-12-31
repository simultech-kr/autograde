# Ubuntu x86-64 표준판의 Node.js 24 대조 시험

저장소 루트에서 증거의 해시를 확인합니다. 기존 빌더와 VM은 실행하지 않습니다.

```sh
(cd docs/testing/assets/fresh82-amd && shasum -a 256 -c SHA256SUMS)
shasum -a 256 -c docs/testing/assets/fresh82-amd/verifier.sha256
.cache/asgi-acceptance/bin/python -ISB tests/isolated/classroom_vm/fresh_node24.py --media ../output --check-inputs
```

원래 시험 장비에서 VM의 기록과 결과 디스크를 다시 대조합니다. 이 확인에는 보존한 R10.49.62 배포 원본과 `build/fresh82-amd/nehalem`이 필요합니다.

```sh
.cache/asgi-acceptance/bin/python -ISB tests/isolated/classroom_vm/fresh_node24.py --media ../output --output build/fresh82-amd/nehalem --verify
```

Node.js 배포 파일은 [v24.18.0 공식 체크섬](https://nodejs.org/en/blog/release/v24.18.0)과 비교합니다. Ubuntu용 일반 Linux x64 아카이브를 사용했습니다.

```sh
printf '%s  %s\n' 783130984963db7ba9cbd01089eaf2c2efb055c7c1693c943174b967b3050cb8 build/field82/node-v24.18.0-linux-x64.tar.gz | shasum -a 256 -c -
```

81차와 82차는 동일한 입력 TAR, Nehalem-v1 가상 CPU 2개, 같은 오프라인 채점 이미지와 시간 제한을 사용했습니다. 비교 단위는 Node.js와 npm을 함께 담은 공식 배포 파일입니다. 81차는 Node.js 26.15.1과 npm 11.21.3, 82차는 Node.js 24.18.0과 npm 11.16.0입니다. 커널 집계만으로 특정 프로세스의 종료 원인이나 버전 간 인과관계를 판정할 수 없습니다.

이 시험의 정상 결과에서는 모든 명령이 종료 코드 0을 반환합니다. 실제 장비와 운영 배포에 대한 승인은 별도입니다.
