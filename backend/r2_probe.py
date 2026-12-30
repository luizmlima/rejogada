"""Explicit, tiny real-R2 drill. Never uploads an arena video or prints signatures."""
import argparse
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from uuid import uuid4
from xml.etree import ElementTree

from backend.r2_cache import make_cache


def verify_anonymous_denied(url):
    try:
        with urlopen(url, timeout=15):
            raise RuntimeError('Anonymous access unexpectedly allowed')
    except HTTPError as exc:
        with exc:
            status = exc.code
            denied = status in (401, 403, 404)
            # R2 may reject an unsigned S3 request as a missing Authorization
            # argument rather than returning HTTP 403. Do not accept other 400s.
            if status == 400:
                try:
                    error = ElementTree.fromstring(exc.read(8192))
                except ElementTree.ParseError:
                    error = None
                if error is not None:
                    denied = (error.tag == 'Error' and
                              error.findtext('Code') == 'InvalidArgument' and
                              (error.findtext('Message') or '').strip().lower() in
                              ('authorization', 'invalid argument: authorization'))
            if not denied:
                raise RuntimeError(f'Could not verify anonymous access (HTTP {status})') from None
            print(f'PASS: unsigned S3 GET rejected (HTTP {status}).')



def verify_signed_cors(url, origin, payload):
    """Check browser-origin GET and Range without printing the signed URL."""
    results = []
    for partial in (False, True):
        headers = {'Origin': origin}
        if partial:
            headers['Range'] = 'bytes=0-3'
        label = 'Range GET' if partial else 'GET'
        try:
            with urlopen(Request(url, headers=headers), timeout=15) as response:
                status = response.status
                allowed = response.headers.get('Access-Control-Allow-Origin')
                if status != (206 if partial else 200):
                    raise RuntimeError(f'R2 {label}: unexpected HTTP {status}')
                if allowed != origin:
                    raise RuntimeError(f'R2 {label}: CORS does not allow {origin} (HTTP {status})')
                expected = payload[:4] if partial else payload
                if response.read(len(expected)+1) != expected:
                    raise RuntimeError(f'R2 {label}: incorrect response body')
                if 'etag' not in response.headers.get('Access-Control-Expose-Headers', '').lower():
                    raise RuntimeError(f'R2 {label}: CORS must expose ETag')
                results.append({'method':label, 'status':status, 'cors_origin_ok':True})
        except HTTPError as exc:
            with exc:
                raise RuntimeError(f'R2 {label}: HTTP {exc.code} for signed URL') from None
        except (URLError, TimeoutError, OSError):
            raise RuntimeError(f'R2 {label}: network/timeout failure') from None
    return results


def probe(cloud, origin, *, prefix='rejogada-smoke/'):
    key = prefix+uuid4().hex
    bucket = cloud.config.bucket
    payload = b'Rejogada synthetic R2 smoke test'
    try:
        cloud.client.put_object(Bucket=bucket, Key=key, Body=payload, ContentType='application/octet-stream', CacheControl='no-store')
        verify_anonymous_denied(f'{cloud.config.endpoint}/{bucket}/{key}')
        url = cloud.client.generate_presigned_url('get_object',Params={'Bucket':bucket,'Key':key},ExpiresIn=60)
        results = verify_signed_cors(url, origin, payload)
        print(f'PASS: private S3 endpoint, signed GET, byte range and CORS ({origin}).', flush=True)
        return results
    finally:
        cloud.client.delete_object(Bucket=bucket,Key=key)
        print('Synthetic object removed.', flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--confirm-private-bucket', action='store_true', required=True)
    parser.add_argument('--origin', choices=('https://rejogada.com.br', 'http://127.0.0.1:8765'), default='https://rejogada.com.br')
    args = parser.parse_args()
    with TemporaryDirectory(prefix='rejogada-r2-probe-') as temp:
        cloud = make_cache(Path(temp))
        if cloud is None:
            parser.error('R2 disabled; configure private test bucket first')
        if args.origin == 'http://127.0.0.1:8765' and cloud.config.bucket != 'rejogada-homologacao':
            parser.error('Local browser origin requires dedicated test bucket')
        probe(cloud, args.origin)


if __name__=='__main__':
    main()
