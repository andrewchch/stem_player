import io
import json
import tempfile
import unittest
from pathlib import Path

import app as stem_app


class StemAppTestCase(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        stem_app.STEMS_DIR = Path(self.temp_dir.name)
        self.client = stem_app.app.test_client()

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_lists_no_stems_initially(self):
        response = self.client.get('/api/stems')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json(), [])

    def test_upload_rejects_non_audio_file(self):
        response = self.client.post(
            '/api/upload',
            data={'files': (io.BytesIO(b'data'), 'notes.txt')},
            content_type='multipart/form-data',
        )
        self.assertEqual(response.status_code, 400)

    def test_upload_and_list_audio_file(self):
        upload = self.client.post(
            '/api/upload',
            data={'files': (io.BytesIO(b'RIFF....WAVE'), 'drums.wav')},
            content_type='multipart/form-data',
        )
        self.assertEqual(upload.status_code, 200)
        self.assertIn('drums.wav', upload.get_json()['uploaded'])

        stems = self.client.get('/api/stems')
        self.assertEqual(stems.status_code, 200)
        data = stems.get_json()
        self.assertEqual(len(data), 1)
        self.assertEqual(data[0]['name'], 'drums.wav')
        self.assertEqual(data[0]['url'], '/stems/drums.wav')
        self.assertIn('size', data[0])
        self.assertIn('added', data[0])

    # ---- folder API tests ----

    def test_list_folders_empty(self):
        response = self.client.get('/api/folders')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json(), [])

    def test_create_folder(self):
        response = self.client.post(
            '/api/folders',
            data=json.dumps({'name': 'project1'}),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()['name'], 'project1')
        folders = self.client.get('/api/folders').get_json()
        self.assertIn('project1', folders)

    def test_create_folder_invalid_name(self):
        response = self.client.post(
            '/api/folders',
            data=json.dumps({'name': ''}),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 400)

    def test_upload_to_folder(self):
        # Create folder first
        self.client.post(
            '/api/folders',
            data=json.dumps({'name': 'band'}),
            content_type='application/json',
        )

        upload = self.client.post(
            '/api/upload',
            data={
                'files': (io.BytesIO(b'RIFF....WAVE'), 'guitar.wav'),
                'folder': 'band',
            },
            content_type='multipart/form-data',
        )
        self.assertEqual(upload.status_code, 200)
        self.assertIn('guitar.wav', upload.get_json()['uploaded'])

        stems = self.client.get('/api/stems?folder=band')
        self.assertEqual(stems.status_code, 200)
        data = stems.get_json()
        self.assertEqual(len(data), 1)
        self.assertEqual(data[0]['name'], 'guitar.wav')
        self.assertEqual(data[0]['url'], '/stems/band/guitar.wav')

    def test_upload_to_nonexistent_folder_fails(self):
        response = self.client.post(
            '/api/upload',
            data={
                'files': (io.BytesIO(b'RIFF....WAVE'), 'bass.wav'),
                'folder': 'nope',
            },
            content_type='multipart/form-data',
        )
        self.assertEqual(response.status_code, 404)

    def test_list_stems_for_nonexistent_folder_fails(self):
        response = self.client.get('/api/stems?folder=nope')
        self.assertEqual(response.status_code, 404)

    def test_list_stems_for_folder_with_special_characters(self) -> None:
        folder = stem_app.STEMS_DIR / 'My Project'
        folder.mkdir()
        (folder / 'mix #1.wav').write_bytes(b'audio')

        response = self.client.get('/api/stems', query_string={'folder': 'My Project'})
        self.assertEqual(response.status_code, 200)
        stems = response.get_json()
        self.assertEqual(stems[0]['name'], 'mix #1.wav')
        self.assertEqual(stems[0]['url'], '/stems/My%20Project/mix%20%231.wav')
        audio = self.client.get(stems[0]['url'])
        self.assertEqual(audio.status_code, 200)
        self.assertEqual(audio.data, b'audio')
        audio.close()

    def test_folder_symlink_outside_storage_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as outside:
            (stem_app.STEMS_DIR / 'Outside Project').symlink_to(outside, target_is_directory=True)
            response = self.client.get('/api/stems', query_string={'folder': 'Outside Project'})
        self.assertEqual(response.status_code, 404)

    def test_admin_page_renders(self):
        response = self.client.get('/admin')
        self.assertEqual(response.status_code, 200)
        self.assertIn(b'Admin', response.data)
        self.assertIn(b'/images/stem_player_background2.png', response.data)

    def test_index_page_renders_playback_seek_bar(self):
        response = self.client.get('/')
        self.assertEqual(response.status_code, 200)
        self.assertIn(b'id="playback-seek"', response.data)
        self.assertIn(b'/images/stem_player_background2.png', response.data)

    def test_background_image_is_served(self):
        response = self.client.get('/images/stem_player_background2.png')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.mimetype, 'image/png')
        response.close()

    def test_upload_replaces_existing_file(self):
        self.client.post(
            '/api/folders',
            data=json.dumps({'name': 'proj'}),
            content_type='application/json',
        )
        for content in (b'version1', b'version2'):
            self.client.post(
                '/api/upload',
                data={
                    'files': (io.BytesIO(content), 'track.wav'),
                    'folder': 'proj',
                },
                content_type='multipart/form-data',
            )
        stems = self.client.get('/api/stems?folder=proj').get_json()
        self.assertEqual(len(stems), 1)

    # ---- delete stem tests ----

    def test_delete_stem(self):
        self.client.post(
            '/api/folders',
            data=json.dumps({'name': 'band'}),
            content_type='application/json',
        )
        self.client.post(
            '/api/upload',
            data={
                'files': (io.BytesIO(b'RIFF....WAVE'), 'bass.wav'),
                'folder': 'band',
            },
            content_type='multipart/form-data',
        )
        response = self.client.delete('/api/stems/band/bass.wav')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()['deleted'], 'bass.wav')
        stems = self.client.get('/api/stems?folder=band').get_json()
        self.assertEqual(stems, [])

    def test_delete_stem_nonexistent_file(self):
        self.client.post(
            '/api/folders',
            data=json.dumps({'name': 'band'}),
            content_type='application/json',
        )
        response = self.client.delete('/api/stems/band/missing.wav')
        self.assertEqual(response.status_code, 404)

    def test_delete_stem_nonexistent_folder(self):
        response = self.client.delete('/api/stems/nope/track.wav')
        self.assertEqual(response.status_code, 404)

    def test_delete_stem_invalid_extension(self):
        self.client.post(
            '/api/folders',
            data=json.dumps({'name': 'band'}),
            content_type='application/json',
        )
        response = self.client.delete('/api/stems/band/notes.txt')
        self.assertEqual(response.status_code, 400)


class DefaultStorageRootTestCase(unittest.TestCase):
    def test_default_stems_dir_is_under_data(self):
        """STEMS_DIR must default to /data/stems when STEMS_DIR env var is absent."""
        import importlib
        import os
        import sys

        # Remove any cached module and the env override so we test the true default.
        env_backup = os.environ.pop("STEMS_DIR", None)
        try:
            # Reload the module without STEMS_DIR in the environment.
            if "app" in sys.modules:
                del sys.modules["app"]
            import app as fresh_app
            self.assertEqual(fresh_app.STEMS_DIR, Path("/data/stems"))
        finally:
            if env_backup is not None:
                os.environ["STEMS_DIR"] = env_backup
            # Restore original module state so other tests aren't affected.
            if "app" in sys.modules:
                del sys.modules["app"]
            import app  # noqa: F401  – re-import to restore the module


if __name__ == '__main__':
    unittest.main()
