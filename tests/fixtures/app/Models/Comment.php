<?php

namespace App\Models;

use Illuminate\Database\Eloquent\Model;
use Illuminate\Database\Eloquent\Factories\HasFactory;

/**
 * Comment model — fixture file for M1 parser testing.
 *
 * Covers:
 *   - Explicit $table property
 *   - $fillable
 *   - belongsTo Post (→ relates_to edge bidirectional with Post::hasMany)
 *   - belongsTo User (→ relates_to edge)
 */
class Comment extends Model
{
    use HasFactory;

    protected $table = 'comments';

    protected $fillable = [
        'body',
        'post_id',
        'user_id',
    ];

    // --- Relationships ---

    public function post(): \Illuminate\Database\Eloquent\Relations\BelongsTo
    {
        return $this->belongsTo(Post::class);
    }

    public function user(): \Illuminate\Database\Eloquent\Relations\BelongsTo
    {
        return $this->belongsTo(User::class);
    }
}