<?php

namespace App\Models;

use Illuminate\Database\Eloquent\Model;
use Illuminate\Database\Eloquent\Factories\HasFactory;

/**
 * Tag model — fixture file for M1 parser testing.
 *
 * Covers:
 *   - Explicit $table property
 *   - $fillable
 *   - belongsToMany Post (→ relates_to edge bidirectional with Post::belongsToMany)
 */
class Tag extends Model
{
    use HasFactory;

    protected $table = 'tags';

    protected $fillable = [
        'name',
        'slug',
    ];

    // --- Relationships ---

    public function posts(): \Illuminate\Database\Eloquent\Relations\BelongsToMany
    {
        return $this->belongsToMany(Post::class, 'post_tag');
    }
}